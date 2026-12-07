"""Open a browser profile (so the user can click Connect in Claude in Chrome) and notify."""
import subprocess

from .browsers import SYSTEM, get


def notify(title, message):
    """Best-effort desktop notification."""
    try:
        if SYSTEM == "Darwin":
            esc = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
            subprocess.run(["osascript", "-e", f'display notification "{esc(message)}" with title "{esc(title)}"'],
                           capture_output=True, timeout=5)
        elif SYSTEM == "Linux":
            subprocess.run(["notify-send", title, message], capture_output=True, timeout=5)
    except Exception:
        pass


def open_profile(profile, url=None):
    """Launch or focus `profile`'s browser window. Returns a dict."""
    b = get(profile["browser"])
    if not b or not b["installed"]:
        return {"ok": False, "error": f"{profile['browserLabel']} is not installed"}
    args = [f"--profile-directory={profile['dir']}"] + ([url] if url else [])
    try:
        if SYSTEM == "Darwin":
            # -n: a new instance request is forwarded to the running browser, which opens a window in that profile
            subprocess.run(["open", "-na", b["app"], "--args", *args], check=True, timeout=10)
        elif SYSTEM == "Linux":
            subprocess.Popen([b["app"], *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["cmd", "/c", "start", "", b["app"], *args], shell=False)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "browser": b["label"], "profile": profile["display"]}


def reconnect_prompt(profile, account_email):
    """Open the profile and tell the user exactly what to click."""
    r = open_profile(profile)
    who = f" as {account_email}" if account_email else ""
    msg = f"In {profile['display']}: click the Claude icon in the toolbar, sign in{who}, then click Connect."
    if r["ok"]:
        notify("Connect Claude in Chrome", msg)
    r["instructions"] = msg
    return r
