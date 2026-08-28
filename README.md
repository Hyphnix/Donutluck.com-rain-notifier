# Button Watcher

Watches a webpage for a specific element (matched by its `outerHTML`) and
pings you on Discord via webhook the moment it appears. Uses a real Chrome
browser (via Selenium) with a `MutationObserver` injected into the page, so
it reacts to DOM changes rather than just reloading and hoping.

## Files

| File               | What it's for                                              |
|---------------------|-------------------------------------------------------------|
| `button_watcher.py` | The bot itself                                              |
| `settings.json`     | All your configuration (URL, target HTML, webhook, etc.)    |
| `help.py`            | Interactive in-terminal guide — explains everything, no need to read this whole file if you don't want to |
| `chrome_profile/`   | Auto-created folder that stores your logged-in session      |

## 1. Install requirements

```
pip install selenium requests
```

You need Google Chrome installed. Selenium 4.6+ auto-downloads a matching
`chromedriver` for you (Selenium Manager) — no manual driver setup needed
in most cases.

## 2. Configure `settings.json`

| Key                       | Meaning                                                                 |
|----------------------------|--------------------------------------------------------------------------|
| `url`                      | The page to watch                                                       |
| `target_outer_html`        | The HTML (or a distinctive fragment of it) of the element you're waiting for |
| `match_as_substring`       | `true` = match if `target_outer_html` appears *inside* an element's HTML (recommended, forgiving). `false` = requires an exact full match. |
| `discord_webhook_url`      | Your Discord webhook URL                                                |
| `discord_user_id`          | Your numeric Discord user ID (so `<@id>` actually pings you)            |
| `check_interval_seconds`   | How often (seconds) to check the observer's result                      |
| `headless`                 | `true` = run Chrome invisibly. `false` = show the browser window        |
| `stop_after_first_hit`     | `true` = stop after the first match. `false` = keep watching for repeat appearances |
| `profile_dir`              | Folder used to store your saved browser session (cookies, login, etc.) |

**Important:** `target_outer_html` is JSON, so any `"` inside your HTML
must be escaped as `\"`. Example:

```json
"target_outer_html": "<button class=\"buy-now\" data-id=\"1234\">Buy Now</button>"
```

### Finding the right `target_outer_html`

1. Open the page in Chrome, right-click the button → **Inspect**.
2. In DevTools, right-click the highlighted element in the Elements panel →
   **Copy → Copy outerHTML**.
3. Paste it into `target_outer_html`, escaping the quotes as above — or
   just paste a short, distinctive fragment of it (e.g. a unique `id` or
   `data-*` attribute) instead of the whole thing. Shorter and more unique
   is more robust than exact-and-complete.

## 3. Log in (only if the site requires it)

If the button only appears while logged in, run setup once:

```
python button_watcher.py --setup
```

This opens a real, visible Chrome window. Log in manually, then return to
the terminal and press Enter. Your session is saved to `chrome_profile/`
and reused automatically on normal runs — you won't need to log in again
unless the session expires or you delete that folder.

## 4. Run it

```
python button_watcher.py
```

The bot opens the page, injects a `MutationObserver` that watches the
whole DOM for changes, and checks its result every
`check_interval_seconds`. When it finds your target element, it posts a
ping (`<@your_id>`) plus a snippet of the matched HTML to your Discord
webhook.

Press **Ctrl+C** at any time to stop cleanly — the browser will close
properly rather than being left running in the background.

## 5. Need a refresher later — or something's broken?

Run:

```
python help.py
```

for an interactive menu covering everything above, **plus option `d`:
Diagnose & Fix**. It actively checks and repairs:

- Python version and pip availability
- Missing or outdated `selenium`/`requests` packages (offers to install/upgrade)
- Broken `settings.json` (invalid JSON, unescaped quotes, BOM, duplicate keys) — auto-repairs or rebuilds it via a plain-English wizard
- Missing/placeholder required fields
- Wrong types (e.g. `"true"` instead of `true`), stray whitespace/quotes, a `url` missing `https://`
- A `check_interval_seconds` that's missing, invalid, or too aggressive
- A `discord_user_id` that doesn't look like a real Discord ID
- A `discord_webhook_url` that's malformed or was deleted (checks Discord directly, and can optionally send a live test message)
- A `profile_dir` that isn't writable
- A target `url` that isn't reachable (with specific advice for SSL errors, connection errors, blocked requests, etc.)
- Chrome/Selenium failing to launch — including two specific, auto-fixable causes: a leftover Chrome/chromedriver process still running (`"user data directory is already in use"`), and a stale cached driver after a Chrome update (`"session not created"` / version mismatch)

Nothing is changed without asking you first.

There's also option **`r`: Reset everything**, which deletes `settings.json`
and your saved `chrome_profile/` session and offers to run the setup wizard
again — useful if things get into a confusing state and you'd rather just
start clean.

### Double-clicking instead

On Windows, `.py` files are normally associated with Python, so
double-clicking `help.py` directly should just work — it opens a console
window and stays open because the menu waits for your input. If that
doesn't work for you (some setups open `.py` files in a text editor
instead of running them), double-click **`run_help.bat`** instead — it
does the same thing but is guaranteed to open a console and run the
script regardless of your file associations.

## Troubleshooting

- **`JSONDecodeError`** — you almost certainly have an unescaped `"`
  inside `target_outer_html`. See the escaping note above.
- **Site blocks headless browsers** — try `"headless": false` temporarily
  to confirm; some sites fingerprint headless Chrome.
- **Session doesn't stick** — make sure you're not deleting/moving the
  `chrome_profile/` folder, and that `profile_dir` in `settings.json`
  hasn't changed between `--setup` and normal runs.
- **Discord webhook 401/404** — the webhook URL is wrong or was deleted;
  regenerate it in your Discord server's channel settings → Integrations
  → Webhooks.
