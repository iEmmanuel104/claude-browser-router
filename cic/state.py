"""Persistent state at ~/.config/cic/state.json (atomic writes)."""
import json
import os
import tempfile
import time

from . import STATE_DIR, STATE_FILE

EMPTY = {"devices": {}, "prefs": {}, "mcpTabs": {}, "session": {}, "accounts": {}, "lists": {}, "sessions": {}}


def load():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except Exception:
        s = {}
    for k, v in EMPTY.items():
        s.setdefault(k, type(v)())
    return s


def save(s):
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    os.chmod(STATE_DIR, 0o700)  # holds account emails: owner only
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".state.")  # mkstemp files are 0600
    with os.fdopen(fd, "w") as f:
        json.dump(s, f, indent=2, sort_keys=True)
    os.replace(tmp, STATE_FILE)


def now():
    return int(time.time())


def record_devices(s, devices, account_key):
    """Merge a list_connected_browsers result into state. Returns ids seen."""
    ids = []
    for d in devices:
        did = d.get("deviceId")
        if not did:
            continue
        ids.append(did)
        cur = s["devices"].setdefault(did, {})
        cur.update({
            "reportedName": d.get("name"),
            "osPlatform": d.get("osPlatform"),
            "isLocal": d.get("isLocal"),
            "lastSeen": now(),
            "connected": True,
        })
        if d.get("connectedAt"):
            cur["connectedAt"] = int(d["connectedAt"]) // 1000
        if "onThisComputer" in d:
            cur["onThisComputer"] = d["onThisComputer"]
        if account_key:
            accts = set(cur.get("accounts", []))
            accts.add(account_key)
            cur["accounts"] = sorted(accts)
        if d.get("inUse"):
            s["session"]["inUse"] = did
    for did, cur in s["devices"].items():
        if did not in ids and (not account_key or account_key in cur.get("accounts", [])):
            cur["connected"] = False
    s["session"]["listedAt"] = now()
    if account_key:
        s.setdefault("lists", {})[account_key] = {
            "at": now(), "ids": ids,
            "inUse": next((d["deviceId"] for d in devices if d.get("inUse")), None)}
    return ids


def session_account(s, session_id, disk_account):
    """The account a Claude session runs as: recorded at its SessionStart; else the disk login."""
    rec = s.get("sessions", {}).get(session_id or "")
    if rec and rec.get("key"):
        return {"key": rec["key"], "email": rec.get("email"), "orgId": rec.get("orgId"), "recorded": True,
                "source": rec.get("source", "start")}
    return dict(disk_account, recorded=False)


def remember_session(s, session_id, acct, source="start"):
    """source: 'start' (SessionStart hook) or 'inferred' (from the session's own browser list)."""
    if not session_id or not acct.get("key"):
        return
    ss = s.setdefault("sessions", {})
    prev = ss.get(session_id, {})
    ss[session_id] = {"key": acct["key"], "email": acct.get("email"), "orgId": acct.get("orgId"),
                      "start": prev.get("start", now()), "source": source, "updated": now()}
    if len(ss) > 50:  # keep the newest 50
        for k in sorted(ss, key=lambda k: ss[k].get("start", 0))[:-50]:
            ss.pop(k)
