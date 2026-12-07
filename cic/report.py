"""Builds the full picture once; used by the CLI, MCP server and hooks."""
import json
import re

import os

from . import changes
from . import devices as dev
from . import router, state as st, system
from .browsers import list_browsers
from .profiles import all_profiles

FDA_FIX = ("macOS blocks reading browser profiles. Grant Full Disk Access to your terminal app "
           "(System Settings → Privacy & Security → Full Disk Access → add iTerm / Claude), then restart it.")


def refresh_mapping(s, profiles, blocked=()):
    """Map devices to profiles via extension storage. A device connected for >2 min whose id is in
    no local profile (all readable) is on another computer."""
    todo = [d for d, v in s["devices"].items() if not v.get("profile") and not v.get("remote")]
    if not (todo and profiles):
        return {}
    found = dev.scan(todo, profiles)
    dev.apply(s, found)
    if not blocked:
        for did in todo:
            d = s["devices"][did]
            if did not in found and d.get("connectedAt") and st.now() - d["connectedAt"] > 120:
                d["remote"] = True
                d["remoteEvidence"] = "deviceId not stored in any browser profile on this Mac"
    return found


STALE_AFTER = 60  # seconds: device lists older than this are flagged


def _ago(ts):
    if not ts:
        return "never"
    sec = max(0, st.now() - int(ts))
    return f"{sec}s ago" if sec < 120 else f"{sec // 60} min ago" if sec < 7200 else f"{sec // 3600} h ago"


def build(s=None, with_version=False, scan=True, acct=None):
    """Everything is re-read live except the device list, which only Claude can fetch
    (list_connected_browsers); that part carries its age and a stale flag."""
    import time as _t
    s = s if s is not None else st.load()
    disk = system.account()                       # live: ~/.claude.json, re-read every call
    verified = True
    if acct is None:                              # the calling Claude session's own account, if known
        sa = st.session_account(s, os.environ.get("CLAUDE_CODE_SESSION_ID"), disk)
        if sa.get("recorded"):
            acct = {**disk, **{k: sa[k] for k in ("key", "email", "orgId")}}
        else:                                     # session predates the plugin: don't pretend
            acct, verified = disk, not os.environ.get("CLAUDE_CODE_SESSION_ID")
    akey = acct.get("key")
    if akey:
        s.setdefault("accounts", {})[akey] = {"email": acct["email"], "orgId": acct["orgId"]}
    browsers = list_browsers()                    # live: installed / running / native hosts
    profiles, blocked = all_profiles()            # live: Local State + extension folders
    if scan:
        refresh_mapping(s, profiles, blocked)
    pref = router.get_pref(s, acct)
    pref_dev = router.device_for_pref(s, pref, akey)
    paired = system.paired_device()
    lst = s.get("lists", {}).get(akey) or {}
    listed_ids = set(lst.get("ids", []))
    list_age = (st.now() - lst["at"]) if lst.get("at") else None
    stale = list_age is None or list_age > STALE_AFTER
    devs = []
    for did, d in sorted(s["devices"].items(), key=lambda kv: -kv[1].get("lastSeen", 0)):
        mine = did in listed_ids or akey in d.get("accounts", [])
        devs.append({
            "deviceId": did, "label": dev.device_label(s, did), "reportedName": d.get("reportedName"),
            "profile": d.get("profile"), "where": dev.where(d),
            "connected": did in listed_ids,       # for THIS account, as of its last list
            "accounts": d.get("accounts", []), "forThisAccount": mine,
            "paired": did == paired.get("id"), "preferred": did == pref_dev,
            "inUse": did == lst.get("inUse"), "lastSeen": d.get("lastSeen"),
        })
    connected_dirs = {(d["profile"]["browser"], d["profile"]["dir"]) for d in devs
                      if d["profile"] and d["connected"]}
    known_accts = s.get("accounts", {})
    for p in profiles:
        ident = dev.extension_identity(p, known_accts) if p["hasExtension"] else None
        p["signedIn"] = ident                     # live: read from the extension's own storage
        p["signedInThisAccount"] = bool(ident and acct.get("orgId") and ident.get("orgId") == acct["orgId"])
        p["connected"] = (p["browser"], p["dir"]) in connected_dirs
        p["preferred"] = bool(pref and pref["browser"] == p["browser"] and pref["dir"] == p["dir"])
    new_events = changes.detect(s, disk, profiles)
    info = {
        "events": new_events, "recentEvents": changes.recent(s, since=st.now() - 6 * 3600),
        "checkedAt": int(_t.time()), "machine": system.machine(), "account": acct, "diskAccount": disk,
        "accountVerified": verified,
        "sessions": _recent_sessions(s, disk), "paired": paired,
        "browsers": browsers, "profiles": profiles, "blocked": blocked,
        "devices": devs, "preference": pref, "preferredDevice": pref_dev,
        "otherComputers": [d for d in devs if d["where"] == "other computer" and d["connected"]],
        "deviceList": {"at": lst.get("at"), "ageSeconds": list_age, "stale": stale},
    }
    if with_version:
        info["claudeCode"] = system.claude_code_version()
    return s, info


def _recent_sessions(s, disk):
    out = []
    for sid, r in sorted(s.get("sessions", {}).items(), key=lambda kv: -kv[1].get("start", 0))[:5]:
        out.append({"id": sid, "email": r.get("email"), "start": r.get("start"),
                    "differsFromDisk": r.get("key") != disk.get("key")})
    return out


def _who(ident, accounts_by_org=None):
    if not ident or not ident.get("orgId"):
        return "not signed in"
    return ident["email"] or f"another Claude account (org {ident['orgId'][:8]})"


def text(info, verbose=True):
    import datetime
    L = []
    m, a = info["machine"], info["account"]
    dl = info["deviceList"]
    L.append(f"Checked {datetime.datetime.fromtimestamp(info['checkedAt']).strftime('%H:%M:%S')} · "
             f"{m.get('computerName') or m['host']} · {m['os']} {m['arch']}"
             + (f" · Claude Code {info['claudeCode']}" if info.get("claudeCode") else ""))
    d = info.get("diskAccount") or a
    L.append(f"Claude login on disk (live): {d.get('email') or 'not logged in'}"
             + (f" ({d.get('org')})" if d.get("org") else "")
             + ("" if d.get("key") == a.get("key") else f"   · this view is for {a.get('email')}"))
    if not info.get("accountVerified", True):
        L.append("⚠ This session's Claude in Chrome account is unknown (it started before browser-router). "
                 "Call list_connected_browsers once; until then the view below assumes the login on disk.")
    old = [x for x in info.get("sessions", []) if x["differsFromDisk"]]
    if old:
        L.append("⚠ Claude sessions still running as an older login (they keep it until restarted or /login): "
                 + ", ".join(f"{x['email']} since {datetime.datetime.fromtimestamp(x['start']).strftime('%H:%M')}"
                             for x in old[:3]))
    pref = info["preference"]
    if pref:
        pd = info["preferredDevice"]
        state = ("connected" if pd and any(d["deviceId"] == pd and d["connected"] for d in info["devices"])
                 else "device not seen yet" if not pd else "NOT connected")
        L.append(f"Preferred profile for this account: {pref['display']} [{state}]" + (f" deviceId {pd}" if pd else ""))
    else:
        L.append("Preferred profile for this account: none set (`cic use`).")
    if info["blocked"]:
        L.append(f"! Profile names unreadable for {', '.join(info['blocked'])}. {FDA_FIX}")
    L.append("")
    L.append("Browsers (live):")
    for b in info["browsers"]:
        host = "Claude Code host ✓" if b["claudeCodeHost"] else "no Claude Code native host"
        ext = [p["name"] for p in info["profiles"] if p["browser"] == b["key"] and p["hasExtension"]]
        L.append(f"  {b['label']:<13} {'running' if b['running'] else 'not running':<12} {host:<27}"
                 f"{'official' if b['official'] else 'Chromium (unofficial)':<22}"
                 f"extension in: {', '.join(ext) if ext else ('?' if b['label'] in info['blocked'] else 'none')}")
    if info["profiles"]:
        L.append("")
        L.append("Profiles (live · ★ preferred · ● connected for this account · ext = Claude extension):")
        for p in info["profiles"]:
            if not verbose and not p["hasExtension"]:
                continue
            flags = ("★" if p["preferred"] else " ") + ("●" if p["connected"] else " ")
            extra = ""
            if p["hasExtension"]:
                who = _who(p["signedIn"])
                extra = f"  · extension signed in as: {who}"
                if p["signedIn"] and p["signedIn"].get("connectName"):
                    extra += f" · named \"{p['signedIn']['connectName']}\""
                if p["signedIn"] and p["signedIn"].get("since"):
                    extra += f" (since {datetime.datetime.fromtimestamp(p['signedIn']['since']).strftime('%b %d %H:%M')})"
                if p["signedInThisAccount"] and not p["connected"]:
                    extra += ("  ← this account, but not in Claude's browser list"
                              + (" (list is stale: re-list)" if dl["stale"] else
                                 ": click Connect in that extension, or run /chrome"))
            L.append(f"  {flags} {p['display']:<44} [{p['dir']}]" + ("  open" if p["openNow"] else "") + extra)
    L.append("")
    mine = [d for d in info["devices"] if d["connected"]]
    others = [d for d in info["devices"] if not d["connected"]]

    def row(d, live=True):
        tags = [t for t, on in (("connected", live), ("PREFERRED", d["preferred"]),
                                 ("in use", d["inUse"] and live)) if on]
        mapped = ("" if d["profile"] else f"  (Claude shows it as '{d['reportedName']}')" if d["where"] == "other computer"
                  else f"  (shown as '{d['reportedName']}', profile unknown → `cic calibrate`)")
        return f"  {d['label']:<48} {d['where']:<16} {', '.join(tags):<22} id={d['deviceId']}{mapped}"

    who = a.get("email") or "this account"
    age = f"as of {_ago(dl['at'])}" if dl["at"] else "never listed under this account"
    L.append(f"Claude-in-Chrome browsers connected to {who} ({age})"
             + ("  ⚠ STALE: Claude must call list_connected_browsers for live data" if dl["stale"] else "") + ":")
    if mine:
        L.extend(row(d) for d in mine)
    else:
        L.append("  none")
    if verbose and others:
        L.append("Seen before (other accounts or disconnected; not usable now):")
        for d in others:
            accts = ", ".join(x.split("|")[0] for x in d["accounts"])
            L.append(row(d, live=False) + (f"  [{accts}]" if accts else ""))
    if info["otherComputers"]:
        L.append(f"⚠ {len(info['otherComputers'])} connected browser(s) are on another computer.")
    if info.get("recentEvents"):
        L.append("")
        L.append("Recent changes (last 6 h):")
        for e in info["recentEvents"]:
            L.append(f"  {datetime.datetime.fromtimestamp(e['at']).strftime('%H:%M')}  {e['text']}")
    return "\n".join(L)


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _texts(obj):
    """Every string inside a hook's tool_response, whatever its shape."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _texts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _texts(v)


def parse_devices(tool_response):
    """Extract the device list from list_connected_browsers output."""
    if isinstance(tool_response, list) and tool_response and isinstance(tool_response[0], dict) \
            and "deviceId" in tool_response[0]:
        return tool_response
    for t in _texts(tool_response):
        t = t.strip()
        start = t.find("[")
        while start != -1:
            try:
                val, _ = json.JSONDecoder().raw_decode(t[start:])
                if isinstance(val, list) and val and isinstance(val[0], dict) and "deviceId" in val[0]:
                    return val
            except ValueError:
                pass
            start = t.find("[", start + 1)
    return []


def parse_tab_ids(tool_response):
    """Tab ids from any Claude-in-Chrome tool output ('tabId 123', '"tabId":123', 'Tab ID: 123')."""
    ids = set()
    for t in _texts(tool_response):
        for m in re.finditer(r"tab\s*_?id[\"']?\s*[:=]?\s*(\d{6,12})", t, re.I):
            ids.add(int(m.group(1)))
    return ids
