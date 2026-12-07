"""cic: Claude-in-Chrome browser router.

Sees which Claude account is active, which Chromium browsers/profiles exist,
which profiles have the Claude extension, which Claude-in-Chrome devices are
connected (by profile name, not "Browser 1"), and routes each Claude account
to the Chrome profile you chose.
"""
import os

HOME = os.path.expanduser("~")
APP_SUPPORT = os.path.join(HOME, "Library", "Application Support")
STATE_DIR = os.environ.get("CIC_STATE_DIR") or os.path.join(HOME, ".config", "cic")
STATE_FILE = os.path.join(STATE_DIR, "state.json")
CLAUDE_JSON = os.environ.get("CIC_CLAUDE_JSON") or os.path.join(HOME, ".claude.json")

# Claude in Chrome extension ids (store build + the second id the native host allows).
EXT_IDS = ["fcoeoabgfenejglbffodgkkbkcdhcgfn", "dngcpimnedloihjnnfngkgjoidhnaolf"]
NATIVE_HOSTS = [
    "com.anthropic.claude_code_browser_extension",  # Claude Code
    "com.anthropic.claude_browser_extension",       # Claude desktop app
]


def safe(text, limit=60):
    """Untrusted text (profile/device names, labels, page titles) made safe to show in model
    context: one line, printable characters only, length-capped."""
    if text is None:
        return ""
    out = "".join(ch if ch.isprintable() else " " for ch in str(text))
    out = " ".join(out.split())
    return out if len(out) <= limit else out[: limit - 1] + "…"
