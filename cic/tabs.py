"""All open tabs in running Chromium browsers, and focusing one.

Talks to each *real* browser process by pid (JXA `Application(pid)`), so a stray
headless/automation Chrome (e.g. Playwright with its own --user-data-dir) can't
hijack `tell application "Google Chrome"`.

Chrome's scripting tab `id` is the same number the extension (tabs_context_mcp)
uses, so Claude's MCP tabs can be marked and focused.
"""
import json
import os
import re
import subprocess

from . import safe
from .browsers import SYSTEM, list_browsers

_LIST_JS = r'''
function run(argv) {
  const app = Application(parseInt(argv[0]));
  const out = [];
  const ws = app.windows();
  for (let i = 0; i < ws.length; i++) {
    const w = ws[i];
    let ai = 0, mode = "normal", wid = null;
    try { ai = w.activeTabIndex(); } catch (e) {}
    try { mode = w.mode(); } catch (e) {}
    try { wid = w.id(); } catch (e) {}
    out.push({w: i + 1, wid: wid, ai: ai, mode: mode,
              ids: w.tabs.id(), titles: w.tabs.title(), urls: w.tabs.url()});
  }
  let seTitles = [];
  try {
    const se = Application("System Events");
    seTitles = se.processes.whose({unixId: parseInt(argv[0])})[0].windows.name();
  } catch (e) {}
  return JSON.stringify({windows: out, seTitles: seTitles});
}
'''

_FOCUS_JS = r'''
function run(argv) {
  const app = Application(parseInt(argv[0]));
  const tid = String(argv[1]);
  const ws = app.windows();
  for (let i = 0; i < ws.length; i++) {
    const ids = ws[i].tabs.id().map(String);
    const k = ids.indexOf(tid);
    if (k >= 0) {
      ws[i].activeTabIndex = k + 1;
      ws[i].index = 1;
      app.activate();
      return "ok:" + ws[i].tabs[k].title();
    }
  }
  return "notfound";
}
'''


def _jxa(script, *args, timeout=15):
    try:
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", script, *map(str, args)],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("timed out: macOS may be showing an Automation permission dialog "
                           "(allow your terminal to control this browser), or the browser is busy")
    if r.returncode != 0:
        err = r.stderr.strip()
        if "-1743" in err or "Not authorized" in err or "not allowed" in err.lower():
            err = ("not allowed to control this browser: System Settings → Privacy & Security → "
                   "Automation → enable it for your terminal")
        raise RuntimeError(err or "osascript failed")
    return r.stdout.strip()


def browser_processes(b):
    """[(pid, kind)] for a browser's main processes. kind: 'real' or 'automation' (headless /
    remote-debugging / custom --user-data-dir), which we never treat as the user's browser."""
    exe = b["exe"]
    try:
        ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return []
    out = []
    for line in ps.splitlines():
        line = line.strip()
        pid, _, cmd = line.partition(" ")
        if not (cmd == exe or cmd.startswith(exe + " ")):
            continue
        args = cmd[len(exe):]
        if "--type=" in args:
            continue  # helper process
        auto = ("--headless" in args or "--remote-debugging" in args
                or ("--user-data-dir" in args and b["dataDir"] not in args))
        out.append((int(pid), "automation" if auto else "real", args.strip()[:160]))
    return out


def _profile_from_title(se_titles, active_title, browser_label, profiles):
    """Chrome titles windows '<tab> - Google Chrome – <Profile>' when several profiles exist."""
    for t in se_titles:
        if active_title and not t.startswith(active_title[:40]):
            continue
        m = re.search(r" – ([^–]+)$", t)
        if m:
            name = m.group(1).strip()
            for p in profiles:
                if p["browserLabel"] == browser_label and p["name"] == name:
                    return p["display"]
            return f"{browser_label} · {name}"
    return None


def _session_urls(profiles):
    """(browser, dir) -> URLs in that profile's newest Sessions file (fallback profile guess)."""
    out = {}
    url_re = re.compile(rb"https?://[\x21-\x7e]{4,2000}")
    for p in profiles:
        sdir = os.path.join(p["path"], "Sessions")
        try:
            files = [os.path.join(sdir, f) for f in os.listdir(sdir) if f.startswith("Session_")]
            newest = max(files, key=os.path.getmtime) if files else None
            data = b""
            if newest:
                with open(newest, "rb") as fh:
                    data = fh.read()
        except OSError:
            continue
        out[(p["browser"], p["dir"])] = {u.decode("ascii", "ignore") for u in url_re.findall(data)}
    return out


def list_tabs(mcp_tab_ids=None, profiles=None):
    """Returns (tabs, errors). mcp_tab_ids: {tabId:int -> deviceId} marks Claude's tabs."""
    mcp_tab_ids = mcp_tab_ids or {}
    profiles = profiles or []
    tabs, errors = [], []
    if SYSTEM != "Darwin":
        return [], ["tab listing and focus are macOS-only for now"]
    sess = None
    names = {(p["browser"], p["dir"]): p["display"] for p in profiles}
    for b in list_browsers():
        if not b["running"]:
            continue  # never launch a browser just to list it
        for pid, kind, _ in browser_processes(b):
            if kind != "real":
                continue
            try:
                data = json.loads(_jxa(_LIST_JS, pid) or "{}")
            except Exception as e:
                errors.append(f"{b['label']} (pid {pid}): {e}")
                continue
            for w in data.get("windows", []):
                ai = w.get("ai") or 0
                active_title = w["titles"][ai - 1] if 0 < ai <= len(w["titles"]) else ""
                prof = _profile_from_title(data.get("seTitles", []), active_title, b["label"], profiles)
                if not prof and profiles:
                    sess = sess if sess is not None else _session_urls(profiles)
                    score = {k: len(set(w["urls"]) & urls) for k, urls in sess.items() if k[0] == b["key"]}
                    if score and max(score.values()) > 0:
                        best = max(score, key=score.get)
                        prof = names.get(best)
                for i, (tid, title, url) in enumerate(zip(w["ids"], w["titles"], w["urls"]), 1):
                    tid = int(tid)
                    tabs.append({
                        "browser": b["key"], "browserLabel": b["label"], "pid": pid,
                        "window": w["w"], "windowId": w.get("wid"), "index": i, "tabId": tid,
                        "active": i == ai, "incognito": w.get("mode") == "incognito",
                        "title": safe(title, 120), "url": safe(url, 300),
                        "claude": tid in mcp_tab_ids, "claudeDevice": mcp_tab_ids.get(tid),
                        "profile": prof,
                    })
    return tabs, errors


def automation_browsers():
    """Stray headless / automation browser processes (shown by doctor/status)."""
    out = []
    for b in list_browsers():
        for pid, kind, args in browser_processes(b):
            if kind == "automation":
                out.append({"browser": b["label"], "pid": pid, "args": args})
    return out


def focus(tab_id, browser_key=None):
    if SYSTEM != "Darwin":
        return {"ok": False, "error": "tab focus is macOS-only for now"}
    for b in list_browsers():
        if not b["running"] or (browser_key and b["key"] != browser_key):
            continue
        for pid, kind, _ in browser_processes(b):
            if kind != "real":
                continue
            try:
                r = _jxa(_FOCUS_JS, pid, int(tab_id))
            except Exception as e:
                return {"ok": False, "error": f"{b['label']}: {e}"}
            if r.startswith("ok:"):
                return {"ok": True, "browser": b["label"], "title": safe(r[3:], 120)}
    return {"ok": False, "error": f"tab {tab_id} not found in any running browser"}
