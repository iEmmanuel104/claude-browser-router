"""The only place browser-router starts external programs, and only those on the allowlist.

macOS: osascript (tabs, focus, notifications), ps / pgrep (is a browser running), open (open a
profile), scutil (computer name). Linux/Windows: pgrep, tasklist, notify-send, cmd `start`, and
the browsers themselves. claude: `claude --version` and `cic refresh` (claude -p --chrome).
"""
import os
import subprocess

TimeoutExpired = subprocess.TimeoutExpired
DEVNULL = subprocess.DEVNULL

_FIXED = {"osascript", "ps", "pgrep", "open", "scutil", "notify-send", "tasklist", "cmd", "claude"}


def _browser_exes():
    from .browsers import BROWSERS
    return {os.path.basename(app) for _, _, _, per_os, _ in BROWSERS for app, _, _ in per_os.values()}


def _check(args):
    name = os.path.basename(str(args[0]))
    if name not in _FIXED and name not in _browser_exes():
        raise PermissionError(f"browser-router does not run '{name}'")


def run(args, timeout=10, **kw):
    """subprocess.run for an allowlisted program; captures text output by default."""
    _check(args)
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    return subprocess.run(list(args), timeout=timeout, **kw)


def spawn(args):
    """Start an allowlisted program without waiting (opening a browser on Linux/Windows)."""
    _check(args)
    return subprocess.Popen(list(args), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
