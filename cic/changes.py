"""Detect what changed since the last check: Claude login on disk, and which Claude
account each browser profile's extension is signed into."""
from . import state as st

MAX_EVENTS = 30


def _who(accounts, org_id):
    if not org_id:
        return "not signed in"
    for a in accounts.values():
        if a.get("orgId") == org_id:
            return a.get("email") or org_id[:8]
    return f"another Claude account ({org_id[:8]})"


def detect(s, disk_account, profiles):
    """Compare with the snapshot in state, record events, update the snapshot. Returns new events."""
    snap = s.setdefault("snapshot", {})
    events = []
    accounts = s.get("accounts", {})

    prev = snap.get("diskAccount")
    cur = disk_account.get("key")
    if prev and cur and prev != cur:
        events.append({"type": "claude-login", "from": prev.split("|")[0], "to": cur.split("|")[0],
                       "text": f"Claude login changed: {prev.split('|')[0]} → {cur.split('|')[0]}"})
    if cur:
        snap["diskAccount"] = cur

    ids = snap.setdefault("extensionIdentity", {})
    for p in profiles:
        if not p.get("hasExtension"):
            continue
        key = f"{p['browser']}|{p['dir']}"
        org = (p.get("signedIn") or {}).get("orgId")
        if key in ids and ids[key] != org:
            events.append({"type": "extension-signin", "profile": p["display"],
                           "from": _who(accounts, ids[key]), "to": _who(accounts, org),
                           "text": f"{p['display']}: Claude extension now signed in as {_who(accounts, org)} "
                                   f"(was {_who(accounts, ids[key])})"})
        elif key not in ids and org:
            events.append({"type": "extension-new", "profile": p["display"], "to": _who(accounts, org),
                           "text": f"{p['display']}: Claude extension signed in as {_who(accounts, org)}"})
        ids[key] = org

    if events:
        log = s.setdefault("events", [])
        for e in events:
            e["at"] = st.now()
        log.extend(events)
        del log[:-MAX_EVENTS]
    return events


def recent(s, since=None, limit=10):
    ev = s.get("events", [])
    if since:
        ev = [e for e in ev if e.get("at", 0) >= since]
    return ev[-limit:]
