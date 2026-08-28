"""
button_watcher.py

Opens a webpage, injects a MutationObserver into the page, and polls the
observer's result every N seconds. When an element whose outerHTML matches
the target appears, it pings a Discord user via webhook.

Config lives in settings.json (same folder as this script).

SESSION / LOGIN:
    Run with --setup first if the site needs you to be logged in:

        python button_watcher.py --setup

    This opens a real (visible) Chrome window using a persistent profile
    folder. Log in manually, then come back to the terminal and press
    Enter. Your session (cookies, local storage, etc.) is saved to that
    profile folder on disk, so normal runs afterward reuse it and stay
    logged in — no need to log in again.

    Normal run (after setup, if login was needed):

        python button_watcher.py

Requirements:
    pip install selenium requests

You also need Chrome installed. Selenium 4.6+ auto-downloads a matching
chromedriver via Selenium Manager, so plain `pip install selenium` is
usually enough.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import WebDriverException

SETTINGS_PATH = Path(__file__).with_name("settings.json")
DEFAULT_PROFILE_DIR = Path(__file__).with_name("chrome_profile")

# JS injected into the page. Sets up a MutationObserver that watches the
# whole document for added/changed nodes. Whenever something changes, it
# rescans for an element whose outerHTML matches the target and, if found,
# stashes the result on `window.__watcherMatch`. Python polls that variable
# every CHECK_INTERVAL_SECONDS instead of the observer calling back directly
# (Selenium has no native JS->Python callback channel).
OBSERVER_JS = r"""
(function(target, substring) {
    if (window.__watcherInstalled) return; // avoid double-install on re-injection
    window.__watcherInstalled = true;
    window.__watcherMatch = null;

    function scan() {
        if (window.__watcherMatch) return; // already found, stop rescanning
        const all = document.querySelectorAll('*');
        for (const el of all) {
            const html = el.outerHTML;
            if (!html) continue;
            if (substring) {
                if (html.indexOf(target) !== -1) {
                    window.__watcherMatch = html;
                    return;
                }
            } else {
                if (html.trim() === target.trim()) {
                    window.__watcherMatch = html;
                    return;
                }
            }
        }
    }

    // Initial scan in case it's already present on load.
    scan();

    const observer = new MutationObserver(function(mutations) {
        scan();
    });
    observer.observe(document.documentElement, {
        childList: true,
        subtree: true,
        attributes: true,
        characterData: false
    });
    window.__watcherObserver = observer;
})(arguments[0], arguments[1]);
"""

POLL_JS = "return window.__watcherMatch || null;"


def load_settings():
    if not SETTINGS_PATH.exists():
        print(f"[!] settings.json not found at {SETTINGS_PATH}", file=sys.stderr)
        sys.exit(1)
    with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def build_driver(headless: bool, profile_dir: Path):
    profile_dir.mkdir(parents=True, exist_ok=True)

    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--window-size=1280,1024")
    options.add_argument(f"--user-data-dir={profile_dir.resolve()}")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
    return webdriver.Chrome(options=options)


def inject_observer(driver, target_outer_html: str, match_as_substring: bool):
    driver.execute_script(OBSERVER_JS, target_outer_html, match_as_substring)


def send_discord_ping(webhook_url: str, user_id: str, url: str, matched_html: str):
    content = (
        f"<@{user_id}> The button appeared on {url} 🎯\n"
        f"```html\n{matched_html[:1500]}\n```"
    )
    payload = {"content": content}
    resp = requests.post(webhook_url, json=payload, timeout=15)
    if resp.status_code not in (200, 204):
        print(f"[!] Discord webhook failed: {resp.status_code} {resp.text}", file=sys.stderr)
    else:
        print("[+] Discord ping sent.")


def run_setup(settings, profile_dir: Path):
    """
    Opens a visible browser using the persistent profile so the user can log
    in by hand. Session data is written to profile_dir automatically by
    Chrome as the user interacts with the site (cookies, local storage,
    etc.), so simply logging in and then closing/continuing is enough —
    nothing extra needs to be exported.
    """
    url = settings["url"]
    print(f"[*] Setup mode: opening {url} in a visible browser window.")
    driver = build_driver(headless=False, profile_dir=profile_dir)
    try:
        driver.get(url)
        print("[*] Log in to your account in the opened browser window.")
        input("[*] Once you're logged in, come back here and press Enter to save the session... ")
        print(f"[+] Session saved to: {profile_dir.resolve()}")
        print("[+] You can now run the script normally: python button_watcher.py")
    finally:
        driver.quit()


def run_watch(settings, profile_dir: Path):
    url = settings["url"]
    target_outer_html = settings["target_outer_html"]
    match_as_substring = settings.get("match_as_substring", True)
    webhook_url = settings["discord_webhook_url"]
    user_id = settings["discord_user_id"]
    interval = settings.get("check_interval_seconds", 10)
    headless = settings.get("headless", True)
    stop_after_first_hit = settings.get("stop_after_first_hit", True)

    print(f"[*] Opening {url}")
    driver = build_driver(headless=headless, profile_dir=profile_dir)
    try:
        driver.get(url)
        inject_observer(driver, target_outer_html, match_as_substring)
        print(f"[*] Observer installed. Polling every {interval}s... (Ctrl+C to stop)")

        while True:
            try:
                match = driver.execute_script(POLL_JS)
            except WebDriverException as e:
                # Page may have navigated and killed the observer/context.
                # Re-inject and keep going.
                print(f"[!] execute_script failed ({e}); re-injecting observer.", file=sys.stderr)
                try:
                    inject_observer(driver, target_outer_html, match_as_substring)
                except WebDriverException:
                    pass
                time.sleep(interval)
                continue

            if match:
                print("[+] Match found!")
                send_discord_ping(webhook_url, user_id, url, match)
                if stop_after_first_hit:
                    break
                else:
                    # Reset so the observer can catch a future re-appearance.
                    driver.execute_script("window.__watcherMatch = null;")
            else:
                print(f"[.] Not found yet. Checking again in {interval}s...")

            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n[*] Ctrl+C received, stopping...")
    finally:
        driver.quit()
        print("[*] Browser closed. Bye!")


def main():
    parser = argparse.ArgumentParser(description="Watch a page for a button and ping Discord when it appears.")
    parser.add_argument(
        "--setup",
        action="store_true",
        help="Open a visible browser to log in manually and save the session for later runs.",
    )
    args = parser.parse_args()

    settings = load_settings()
    profile_dir = Path(settings.get("profile_dir", str(DEFAULT_PROFILE_DIR)))

    if args.setup:
        run_setup(settings, profile_dir)
    else:
        try:
            run_watch(settings, profile_dir)
        except KeyboardInterrupt:
            # Safety net in case Ctrl+C lands outside the inner try (e.g.
            # during driver startup, before the loop's own handler is live).
            print("\n[*] Ctrl+C received, stopping...")


if __name__ == "__main__":
    main()
