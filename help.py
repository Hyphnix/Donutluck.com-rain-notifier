"""
help.py

Interactive terminal guide for button_watcher.py, plus a "Diagnose & Fix"
mode that actually checks your setup for common problems and repairs them
where it can, instead of just describing the fix.

Usage:
    python help.py
"""

import importlib.util
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

SETTINGS_PATH = Path(__file__).with_name("settings.json")
PROFILE_DIR_DEFAULT = Path(__file__).with_name("chrome_profile")

DEFAULT_SETTINGS = {
    "url": "https://example.com/some-page",
    "target_outer_html": '<button class="buy-now" data-id="1234">Buy Now</button>',
    "match_as_substring": True,
    "discord_webhook_url": "https://discord.com/api/webhooks/XXXXXXXX/XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
    "discord_user_id": "123456789012345678",
    "check_interval_seconds": 10,
    "headless": True,
    "stop_after_first_hit": True,
    "profile_dir": "./chrome_profile",
}

REQUIRED_KEYS = [
    "url",
    "target_outer_html",
    "discord_webhook_url",
    "discord_user_id",
]

BOOL_KEYS = ["match_as_substring", "headless", "stop_after_first_hit"]

TOPICS = {
    "1": ("What does this bot do?", """
It opens a webpage in a real Chrome browser and watches for a specific
element to appear (matched by its outerHTML — the full HTML of that tag,
including its attributes). As soon as it appears, it sends a message to a
Discord webhook that pings you.

Instead of blindly reloading the page over and over, it injects a
MutationObserver into the page's own JavaScript, which reacts instantly
whenever the page's DOM changes. Python just polls that observer's result
every few seconds (check_interval_seconds in settings.json) instead of
polling the raw page.
"""),
    "2": ("Installing requirements", """
You need:
    pip install selenium requests

...and Google Chrome installed. Selenium 4.6+ will auto-download a
matching chromedriver for you the first time you run it — no manual
driver install needed in most cases.

Tip: option "d" in this menu can check for and install these automatically.
"""),
    "3": ("Setting up settings.json", """
All configuration lives in settings.json:

  url                    - the page to watch
  target_outer_html      - the HTML of the element you're waiting for
  match_as_substring     - true = forgiving partial match (recommended)
                            false = requires an exact full match
  discord_webhook_url    - your Discord webhook URL
  discord_user_id        - your numeric Discord user ID
  check_interval_seconds - how often to check, in seconds
  headless               - true = invisible browser, false = visible
  stop_after_first_hit   - true = stop after first match
  profile_dir            - folder that stores your saved login session

IMPORTANT: target_outer_html is inside a JSON string, so any " character
in your HTML must be escaped as \\". Example:

  "target_outer_html": "<button class=\\"buy-now\\" data-id=\\"1234\\">Buy Now</button>"

Tip: option "d" in this menu can rebuild this file for you through plain
questions, so you never have to hand-escape quotes yourself.
"""),
    "4": ("Finding the right target_outer_html", """
1. Open the page in Chrome, right-click the button -> Inspect.
2. In DevTools' Elements panel, right-click the highlighted element ->
   Copy -> Copy outerHTML.
3. Paste it into target_outer_html in settings.json, escaping the quotes.

Tip: you don't need the whole tag. A short, distinctive fragment (like a
unique id or data-* attribute) is more robust than the full outerHTML,
since sites often add/change other attributes dynamically.
"""),
    "5": ("Logging in / saving your session", """
If the button only shows up while logged in, run:

    python button_watcher.py --setup

This opens a visible Chrome window. Log in by hand, then go back to the
terminal and press Enter. Your session (cookies, local storage, etc.) is
saved to the profile_dir folder (default: ./chrome_profile) and reused
automatically on normal runs, so you stay logged in without repeating
this step every time.
"""),
    "6": ("Running the bot", """
    python button_watcher.py

It opens the page, injects the MutationObserver, and checks for a match
every check_interval_seconds. When found, it posts a ping (<@your_id>)
plus a snippet of the matched HTML to your Discord webhook, then stops
(unless stop_after_first_hit is false, in which case it keeps watching).

Press Ctrl+C at any time to stop cleanly - it closes the browser properly
instead of leaving it running in the background.
"""),
    "7": ("Getting your Discord webhook URL", """
1. In Discord, go to the server -> the channel you want pings in.
2. Channel Settings (gear icon) -> Integrations -> Webhooks.
3. Create a webhook (or use an existing one) -> Copy Webhook URL.
4. Paste it into discord_webhook_url in settings.json.
"""),
    "8": ("Getting your Discord user ID", """
1. In Discord, go to User Settings -> Advanced -> enable Developer Mode.
2. Right-click your own name/avatar anywhere -> Copy User ID.
3. Paste it into discord_user_id in settings.json.

This is what lets the bot actually @-ping you (<@your_id>) rather than
just posting plain text with your name.
"""),
    "9": ("Troubleshooting reference", """
JSONDecodeError
  -> You almost certainly have an unescaped " inside target_outer_html.
     Every " in your HTML needs to be \\" in settings.json.

Site seems to block the bot / nothing ever matches
  -> Try "headless": false temporarily to see what the browser actually
     sees; some sites behave differently or block headless Chrome.

Session doesn't stick between --setup and normal runs
  -> Make sure profile_dir hasn't changed in settings.json, and that
     you haven't deleted/moved the chrome_profile folder.

Discord webhook fails (401/404)
  -> The webhook URL is wrong or was deleted. Regenerate it (see topic 7).

Chrome / chromedriver won't launch
  -> Make sure Google Chrome is installed and up to date. Corporate
     antivirus, VPNs, or proxies can also block Selenium Manager from
     downloading chromedriver the first time.

"user data directory is already in use"
  -> A previous Chrome/chromedriver process is still running in the
     background (often from a crash or a run that wasn't stopped
     cleanly). Close it, or let option "d" find and close it for you.

"This version of ChromeDriver only supports Chrome version X"
  -> Chrome updated itself but the cached driver didn't. Clearing
     Selenium's driver cache fixes this — option "d" can do it.

This is just the written reference — option "d" in the main menu actually
runs these checks against your files and fixes what it can.
"""),
}


# ─────────────────────────────────────────────────────────────
# Small helpers
# ─────────────────────────────────────────────────────────────

def yes_no(question, default=True):
    suffix = " [Y/n] " if default else " [y/N] "
    while True:
        ans = input(question + suffix).strip().lower()
        if ans == "":
            return default
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
            return False
        print("Please answer y or n.")


def ok(msg):
    print(f"  [OK]   {msg}")


def warn(msg):
    print(f"  [!!]   {msg}")


def fixed(msg):
    print(f"  [FIX]  {msg}")


def info(msg):
    print(f"  [..]   {msg}")


def save_settings(data):
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


# ─────────────────────────────────────────────────────────────
# Diagnose & Fix — checks
# ─────────────────────────────────────────────────────────────

def check_python_version():
    print("\n-- Checking Python version --")
    v = sys.version_info
    if v >= (3, 8):
        ok(f"Python {platform.python_version()} — supported.")
    else:
        warn(f"Python {platform.python_version()} is quite old — Selenium 4 needs 3.8+.")
        info("This can't be auto-fixed here. Install a newer Python from python.org,")
        info("then re-run this script with that version.")


def check_pip_available():
    print("\n-- Checking pip --")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "--version"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ok("pip is available.")
        return True
    except Exception:
        warn("pip doesn't seem to be available for this Python.")
        info("Try: python -m ensurepip --upgrade")
        return False


def pip_install(pip_name, upgrade=False):
    cmd = [sys.executable, "-m", "pip", "install"]
    if upgrade:
        cmd.append("--upgrade")
    cmd.append(pip_name)
    try:
        subprocess.check_call(cmd)
        return True, None
    except subprocess.CalledProcessError as e:
        # Common on some Linux distros/newer pip: "externally-managed-environment"
        try:
            out = subprocess.run(cmd + ["--user"], capture_output=True, text=True)
            if out.returncode == 0:
                return True, None
        except Exception:
            pass
        return False, str(e)


def check_packages():
    print("\n-- Checking Python packages --")
    issues = 0
    check_pip_available()
    for pkg, pip_name in (("selenium", "selenium"), ("requests", "requests")):
        if importlib.util.find_spec(pkg) is not None:
            ok(f"{pkg} is installed.")
            continue
        warn(f"{pkg} is NOT installed.")
        issues += 1
        if yes_no(f"Install {pip_name} now with pip?"):
            success, err = pip_install(pip_name)
            if success:
                fixed(f"Installed {pip_name}.")
                issues -= 1
            else:
                warn(f"pip install failed: {err}")
                info(f"Try manually: pip install {pip_name}")
                info("Or, if you see 'externally managed environment': pip install --user " + pip_name)
                info("Or use a virtual environment: python -m venv venv")
        else:
            info(f"Skipped. Install manually later with: pip install {pip_name}")

    # Outdated selenium is a common source of confusing driver errors.
    if importlib.util.find_spec("selenium") is not None:
        try:
            import selenium
            major = int(selenium.__version__.split(".")[0])
            if major < 4:
                warn(f"selenium {selenium.__version__} is quite old (Selenium Manager needs 4.6+).")
                if yes_no("Upgrade selenium now?"):
                    success, err = pip_install("selenium", upgrade=True)
                    if success:
                        fixed("Upgraded selenium.")
                    else:
                        warn(f"Upgrade failed: {err}")
            else:
                ok(f"selenium version {selenium.__version__} looks fine.")
        except Exception:
            pass
    return issues


def try_repair_json_text(text):
    """
    Best-effort repair for the most common settings.json breakage: raw,
    unescaped " characters inside the target_outer_html value (from
    pasting HTML straight from DevTools).
    """
    lines = text.splitlines(keepends=True)
    changed = False
    for i, line in enumerate(lines):
        m = re.match(r'^(\s*"target_outer_html"\s*:\s*)"(.*)"(,?\s*\n?)$', line)
        if not m:
            continue
        prefix, value, trailing = m.groups()
        repaired_value = re.sub(r'(?<!\\)"', r'\\"', value)
        if repaired_value == value:
            continue
        lines[i] = f'{prefix}"{repaired_value}"{trailing}'
        changed = True
    if not changed:
        return None, False
    return "".join(lines), True


def check_duplicate_keys(text):
    """Detects duplicate top-level keys, which silently overwrite each other."""
    seen = {}
    dupes = []

    def hook(pairs):
        for k, v in pairs:
            seen[k] = seen.get(k, 0) + 1
        return dict(pairs)

    try:
        json.loads(text, object_pairs_hook=hook)
    except json.JSONDecodeError:
        return []
    for k, count in seen.items():
        if count > 1:
            dupes.append(k)
    return dupes


def wizard_create_settings(existing=None):
    """
    Ask for each value in plain text (no JSON/escaping knowledge needed)
    and write a fresh, guaranteed-valid settings.json.
    """
    existing = existing or {}
    print("\n  Let's fill in settings.json together. Press Enter to keep the")
    print("  current value shown in [brackets] (or the suggested default).\n")

    def ask(key, prompt, cast=str, default=None):
        current = existing.get(key, default if default is not None else DEFAULT_SETTINGS.get(key))
        raw = input(f"  {prompt} [{current}]: ").strip()
        if raw == "":
            return current
        if cast is bool:
            return raw.lower() in ("y", "yes", "true", "1")
        return raw

    data = {}
    data["url"] = ask("url", "Page URL to watch").strip().strip('"').strip("'")
    print("  (Paste the button's HTML below. You can paste it exactly as copied")
    print("   from DevTools — no need to escape quotes, this wizard handles that.)")
    data["target_outer_html"] = ask("target_outer_html", "Target outerHTML (or a distinctive fragment)")
    data["match_as_substring"] = ask("match_as_substring", "Match as substring? (true/false)", cast=bool)
    data["discord_webhook_url"] = ask("discord_webhook_url", "Discord webhook URL").strip().strip('"').strip("'")
    data["discord_user_id"] = ask("discord_user_id", "Your numeric Discord user ID").strip()
    interval_raw = ask("check_interval_seconds", "Check interval (seconds)", default=10)
    try:
        data["check_interval_seconds"] = max(1, int(interval_raw))
    except (TypeError, ValueError):
        data["check_interval_seconds"] = 10
    data["headless"] = ask("headless", "Run headless (invisible browser)? (true/false)", cast=bool)
    data["stop_after_first_hit"] = ask("stop_after_first_hit", "Stop after first match? (true/false)", cast=bool)
    data["profile_dir"] = ask("profile_dir", "Folder to store your saved login session")

    save_settings(data)
    fixed(f"Wrote a fresh, valid settings.json to {SETTINGS_PATH}")
    return data


def check_settings_file():
    print("\n-- Checking settings.json --")
    if not SETTINGS_PATH.exists():
        warn("settings.json does not exist.")
        if yes_no("Create it now with a step-by-step wizard?"):
            return wizard_create_settings()
        info(f"Skipped. You can copy the template into {SETTINGS_PATH} manually.")
        return None

    raw_bytes = SETTINGS_PATH.read_bytes()
    text = raw_bytes.decode("utf-8-sig")  # utf-8-sig also strips a BOM if present
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        warn("settings.json has a UTF-8 BOM at the start (often added by Notepad on Windows).")
        if yes_no("Strip it now? (some strict JSON readers reject files with a BOM)"):
            SETTINGS_PATH.write_text(text, encoding="utf-8")
            fixed("Removed the BOM.")

    try:
        data = json.loads(text)
        ok("settings.json is valid JSON.")
    except json.JSONDecodeError as e:
        warn(f"settings.json has a JSON error: {e}")
        repaired_text, changed = try_repair_json_text(text)
        data = None
        if changed:
            try:
                data = json.loads(repaired_text)
            except json.JSONDecodeError:
                data = None
            if data is not None:
                info("Found an unescaped \" inside target_outer_html — this is the #1 cause of this error.")
                if yes_no("Auto-fix it by escaping the quotes (keeps everything else unchanged)?"):
                    SETTINGS_PATH.write_text(repaired_text, encoding="utf-8")
                    fixed("Escaped the quotes and saved settings.json.")
                    text = repaired_text
                else:
                    data = None
        if data is None:
            warn("Couldn't confidently auto-repair the exact syntax error.")
            if yes_no("Rebuild settings.json from scratch with the wizard instead? (recommended)"):
                return wizard_create_settings()
            info("Skipped. Open settings.json in a text editor and check the line/column from the error above.")
            return None

    dupes = check_duplicate_keys(text)
    if dupes:
        warn(f"settings.json has duplicate key(s): {', '.join(dupes)} — only the last one actually counts.")
        if yes_no("Rebuild settings.json cleanly with the wizard to remove duplicates?"):
            return wizard_create_settings(existing=data)
        else:
            info("Skipped. Remove the earlier duplicate line(s) by hand if this causes confusion.")

    return data


def check_field_types(data):
    if data is None:
        return data
    print("\n-- Checking field values and types --")
    changed = False

    # Strip stray whitespace/quotes accidentally pasted into text fields.
    for key in ("url", "discord_webhook_url", "discord_user_id", "profile_dir"):
        if key in data and isinstance(data[key], str):
            cleaned = data[key].strip().strip('"').strip("'")
            if cleaned != data[key]:
                warn(f"'{key}' had extra whitespace/quotes around it.")
                data[key] = cleaned
                changed = True
                fixed(f"Cleaned up '{key}'.")

    # Add a scheme to a URL that's missing one.
    if data.get("url") and not re.match(r"^https?://", data["url"]):
        warn(f"'url' is missing http:// or https:// (\"{data['url']}\").")
        if yes_no("Add https:// to the front automatically?"):
            data["url"] = "https://" + data["url"]
            changed = True
            fixed(f"Updated url to {data['url']}")

    # Coerce string "true"/"false"/"yes"/"no" into real booleans.
    for key in BOOL_KEYS:
        if key in data and not isinstance(data[key], bool):
            val = str(data[key]).strip().lower()
            if val in ("true", "yes", "y", "1"):
                warn(f"'{key}' is a text value ('{data[key]}') instead of true/false.")
                data[key] = True
                changed = True
                fixed(f"Converted '{key}' to true.")
            elif val in ("false", "no", "n", "0"):
                warn(f"'{key}' is a text value ('{data[key]}') instead of true/false.")
                data[key] = False
                changed = True
                fixed(f"Converted '{key}' to false.")
            else:
                warn(f"'{key}' has an unrecognized value ('{data[key]}') — expected true or false.")
                if yes_no(f"Set '{key}' to true now? (choose no to set it to false instead)"):
                    data[key] = True
                else:
                    data[key] = False
                changed = True
                fixed(f"Set '{key}' to {data[key]}.")

    # check_interval_seconds should be a sane positive number.
    interval = data.get("check_interval_seconds")
    try:
        interval_num = float(interval)
        bad = interval_num <= 0
    except (TypeError, ValueError):
        interval_num = None
        bad = True
    if bad:
        warn(f"'check_interval_seconds' isn't a valid positive number ('{interval}').")
        if yes_no("Set it to the default (10 seconds)?"):
            data["check_interval_seconds"] = 10
            changed = True
            fixed("Set check_interval_seconds to 10.")
    elif interval_num < 2:
        warn(f"'check_interval_seconds' is very low ({interval_num}s) — this can hammer the page and get you rate-limited or blocked.")
        if yes_no("Bump it up to 5 seconds?"):
            data["check_interval_seconds"] = 5
            changed = True
            fixed("Set check_interval_seconds to 5.")
    else:
        ok("check_interval_seconds looks reasonable.")

    # target_outer_html that isn't a full tag only makes sense as a substring match.
    toh = data.get("target_outer_html", "")
    looks_like_full_tag = toh.strip().startswith("<") and toh.strip().endswith(">")
    if toh and not looks_like_full_tag and data.get("match_as_substring") is False:
        warn("'target_outer_html' looks like a partial fragment, but match_as_substring is false")
        info("(false requires an exact, complete outerHTML match — a fragment will never match).")
        if yes_no("Switch match_as_substring to true?"):
            data["match_as_substring"] = True
            changed = True
            fixed("Set match_as_substring to true.")

    if not changed:
        ok("No type/formatting problems found.")
    else:
        save_settings(data)
        fixed("Saved settings.json with the corrections above.")

    return data


def check_required_keys(data):
    if data is None:
        return data
    print("\n-- Checking required fields --")
    missing = [k for k in REQUIRED_KEYS if k not in data or data[k] in ("", None)]
    placeholders = [k for k in REQUIRED_KEYS if data.get(k) == DEFAULT_SETTINGS.get(k)]

    if not missing and not placeholders:
        ok("All required fields are present and filled in.")
        return data

    for k in missing:
        warn(f"'{k}' is missing.")
    for k in placeholders:
        if k not in missing:
            warn(f"'{k}' still has the placeholder/default value — it probably needs to be your real value.")

    if yes_no("Fix these now, one by one?"):
        for k in set(missing + placeholders):
            new_val = input(f"  Enter value for {k} [{data.get(k, '')}]: ").strip()
            if new_val:
                if k in BOOL_KEYS:
                    data[k] = new_val.lower() in ("y", "yes", "true", "1")
                else:
                    data[k] = new_val
        save_settings(data)
        fixed("Saved updated settings.json.")
    else:
        info("Skipped — remember to fill these in before running the bot.")
    return data


def check_discord_user_id(data):
    if not data or not data.get("discord_user_id"):
        return data
    print("\n-- Checking discord_user_id --")
    uid = str(data["discord_user_id"])
    if uid.isdigit() and 15 <= len(uid) <= 22:
        ok("discord_user_id looks like a valid Discord snowflake ID.")
        return data
    warn(f"discord_user_id ('{uid}') doesn't look like a real Discord ID (should be a plain number, ~17-20 digits).")
    if yes_no("Enter the correct ID now?"):
        new_uid = input("  Discord user ID: ").strip()
        if new_uid:
            data["discord_user_id"] = new_uid
            save_settings(data)
            fixed("Updated discord_user_id.")
    else:
        info("Skipped. See topic 8 in the main menu for how to find it.")
    return data


def check_discord_webhook(data):
    if not data or not data.get("discord_webhook_url"):
        return data
    print("\n-- Checking discord_webhook_url --")
    url = data["discord_webhook_url"]
    pattern = r"^https://(discord|discordapp)\.com/api/webhooks/\d+/[\w-]+$"
    if not re.match(pattern, url):
        warn("discord_webhook_url doesn't match the expected Discord webhook URL format.")
        if yes_no("Enter the correct webhook URL now?"):
            new_url = input("  Webhook URL: ").strip()
            if new_url:
                data["discord_webhook_url"] = new_url
                url = new_url
                save_settings(data)
                fixed("Updated discord_webhook_url.")
        else:
            info("Skipped. See topic 7 in the main menu for how to find it.")
            return data
    else:
        ok("discord_webhook_url format looks correct.")

    if importlib.util.find_spec("requests") is None:
        info("Can't verify it against Discord (requests isn't installed yet).")
        return data

    import requests

    # A GET on a webhook URL returns the webhook's info without posting
    # anything — a safe, silent way to confirm it actually exists.
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            name = resp.json().get("name", "unknown")
            ok(f"Webhook exists and is reachable (Discord shows it as '{name}').")
        elif resp.status_code in (401, 404):
            warn(f"Discord says this webhook doesn't exist (status {resp.status_code}) — it's invalid or was deleted.")
            if yes_no("Enter a corrected webhook URL now?"):
                new_url = input("  Webhook URL: ").strip()
                if new_url:
                    data["discord_webhook_url"] = new_url
                    url = new_url
                    save_settings(data)
                    fixed("Updated discord_webhook_url.")
        else:
            warn(f"Unexpected status checking webhook: {resp.status_code}")
    except Exception as e:
        warn(f"Couldn't reach Discord to verify the webhook: {e}")
        info("Check your internet connection, firewall, or proxy settings.")

    if yes_no("Also send a visible test message to that webhook now, to confirm posting works end-to-end?", default=False):
        try:
            resp = requests.post(url, json={"content": "✅ Test message from button_watcher setup — webhook works!"}, timeout=15)
            if resp.status_code in (200, 204):
                ok("Test message sent successfully.")
            else:
                warn(f"Discord returned status {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            warn(f"Couldn't send the test message: {e}")
    return data


def check_profile_dir(data):
    print("\n-- Checking profile_dir --")
    profile_dir = Path(data.get("profile_dir", str(PROFILE_DIR_DEFAULT))) if data else PROFILE_DIR_DEFAULT
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        test_file = profile_dir / ".write_test"
        test_file.write_text("ok")
        test_file.unlink()
        ok(f"profile_dir ('{profile_dir}') exists and is writable.")
    except Exception as e:
        warn(f"Problem with profile_dir ('{profile_dir}'): {e}")
        info("Try choosing a different folder path in settings.json (avoid special characters / restricted locations).")


def check_url_reachable(data):
    if not data or not data.get("url"):
        return
    print("\n-- Checking that the target URL is reachable --")
    if importlib.util.find_spec("requests") is None:
        info("Skipping (requests isn't installed yet).")
        return
    import requests
    try:
        resp = requests.get(data["url"], timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code < 400:
            ok(f"URL responded with status {resp.status_code}.")
        elif resp.status_code in (403, 406, 429):
            warn(f"URL responded with status {resp.status_code} — the site may be blocking simple requests.")
            info("This is common and often fine — Selenium (a real browser) may still work even though this quick check was blocked.")
        else:
            warn(f"URL responded with status {resp.status_code}. Double check the address is correct.")
    except requests.exceptions.SSLError as e:
        warn(f"SSL certificate error reaching the URL: {e}")
        info("This can mean your system clock is wrong, or a corporate proxy/antivirus is intercepting HTTPS.")
    except requests.exceptions.ConnectionError as e:
        warn(f"Couldn't connect to the URL: {e}")
        info("Check for typos in the URL, your internet connection, or a VPN/proxy blocking it.")
    except Exception as e:
        warn(f"Couldn't reach the URL: {e}")


def kill_stray_chrome_processes():
    system = platform.system()
    killed_any = False
    try:
        if system == "Windows":
            for name in ("chromedriver.exe", "chrome.exe"):
                result = subprocess.run(
                    ["taskkill", "/F", "/IM", name, "/T"],
                    capture_output=True, text=True
                )
                if result.returncode == 0:
                    killed_any = True
        else:
            for name in ("chromedriver", "chrome", "chromium"):
                result = subprocess.run(["pkill", "-f", name], capture_output=True, text=True)
                if result.returncode == 0:
                    killed_any = True
    except FileNotFoundError:
        return False
    return killed_any


def check_chrome_launch():
    print("\n-- Checking that Chrome/Selenium can actually launch --")
    if importlib.util.find_spec("selenium") is None:
        info("Skipping (selenium isn't installed yet — see the package check above).")
        return
    if not yes_no("Test-launch a headless Chrome browser now? (takes a few seconds)", default=False):
        info("Skipped.")
        return

    def attempt():
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--disable-gpu")
        options.add_argument("--no-sandbox")
        driver = webdriver.Chrome(options=options)
        driver.quit()

    try:
        attempt()
        ok("Chrome launched and closed successfully.")
        return
    except Exception as e:
        msg = str(e)
        warn(f"Chrome failed to launch: {msg}")

        if "user data directory is already in use" in msg.lower():
            info("A leftover Chrome/chromedriver process from a previous run is likely blocking this.")
            if yes_no("Try to close stray Chrome/chromedriver processes and retry?"):
                if kill_stray_chrome_processes():
                    fixed("Closed stray Chrome/chromedriver processes.")
                else:
                    warn("Didn't find a way to close them automatically on this system.")
                try:
                    attempt()
                    ok("Chrome launched successfully after closing stray processes.")
                    return
                except Exception as e2:
                    warn(f"Still failing: {e2}")

        elif "only supports chrome version" in msg.lower() or "session not created" in msg.lower():
            info("This usually means Chrome updated but the cached driver didn't match anymore.")
            cache_dir = Path.home() / ".cache" / "selenium"
            if system_is_windows():
                cache_dir = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".cache" / "selenium"
            if cache_dir.exists() and yes_no(f"Clear Selenium's cached driver folder ({cache_dir}) and retry?"):
                try:
                    import shutil
                    shutil.rmtree(cache_dir)
                    fixed("Cleared the driver cache.")
                    attempt()
                    ok("Chrome launched successfully after clearing the cache.")
                    return
                except Exception as e2:
                    warn(f"Still failing after clearing cache: {e2}")
            else:
                info(f"You can manually delete: {cache_dir}")

        elif "cannot find chrome binary" in msg.lower() or "no chrome binary" in msg.lower():
            warn("Google Chrome itself doesn't seem to be installed.")
            info("Download and install it from https://www.google.com/chrome/ then try again.")

        else:
            info("Make sure Google Chrome is installed and up to date.")
            info("Corporate antivirus, VPNs, or proxies can block Selenium Manager from")
            info("downloading chromedriver on first run — try disabling them temporarily.")


def system_is_windows():
    return platform.system() == "Windows"


def reset_everything():
    print("\n-- Reset everything --")
    warn("This deletes settings.json and your saved chrome_profile (login session).")
    if not yes_no("Are you sure you want to do a full reset?", default=False):
        info("Cancelled — nothing was deleted.")
        return
    import shutil
    if SETTINGS_PATH.exists():
        SETTINGS_PATH.unlink()
        fixed("Deleted settings.json.")
    if PROFILE_DIR_DEFAULT.exists():
        shutil.rmtree(PROFILE_DIR_DEFAULT, ignore_errors=True)
        fixed("Deleted chrome_profile/.")
    if yes_no("Run the settings wizard now to start fresh?"):
        wizard_create_settings()


def run_diagnostics():
    print("\n=== Diagnose & Fix ===")
    print("This will check your setup and offer to fix problems as it finds them.\n")

    check_python_version()
    check_packages()
    data = check_settings_file()
    data = check_field_types(data)
    data = check_required_keys(data)
    data = check_discord_user_id(data)
    data = check_discord_webhook(data)
    check_profile_dir(data)
    check_url_reachable(data)
    check_chrome_launch()

    print("\n=== Done ===")
    print("Re-run this check any time with option 'd' from the main menu.")


# ─────────────────────────────────────────────────────────────
# Menu
# ─────────────────────────────────────────────────────────────

def print_menu():
    print("\n=== Button Watcher Help ===")
    for key, (title, _) in TOPICS.items():
        print(f"  {key}. {title}")
    print("  d. Diagnose & Fix (checks your setup and fixes what it can)")
    print("  r. Reset everything (delete settings.json + saved login, start over)")
    print("  q. Quit")


def main():
    print("Welcome! This is an interactive guide to button_watcher.py.")
    while True:
        print_menu()
        choice = input("\nPick an option, or 'q' to quit: ").strip().lower()
        if choice in ("q", "quit", "exit"):
            print("Bye!")
            input("(press Enter to close this window)")
            sys.exit(0)
        if choice == "d":
            try:
                run_diagnostics()
            except Exception:
                import traceback
                traceback.print_exc()
                warn("Diagnostics hit an unexpected error (see above) — everything checked before this is still fine.")
            input("\n(press Enter to go back to the menu)")
            continue
        if choice == "r":
            try:
                reset_everything()
            except Exception:
                import traceback
                traceback.print_exc()
            input("\n(press Enter to go back to the menu)")
            continue
        topic = TOPICS.get(choice)
        if not topic:
            print("Not a valid option, try again.")
            continue
        title, body = topic
        print(f"\n--- {title} ---")
        print(body.strip())
        input("\n(press Enter to go back to the menu)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBye!")
    except Exception:
        # If something unexpected goes wrong, print it and pause so a
        # double-clicked window doesn't just flash and vanish.
        import traceback
        traceback.print_exc()
        input("\nSomething went wrong (see above). Press Enter to close this window...")
