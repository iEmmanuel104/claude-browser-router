#!/usr/bin/env python3
"""SessionStart hook: route Claude in Chrome to this account's preferred profile and
tell Claude which browser is which. Never fails the session."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except Exception:
        data = {}
    from cic import report, router, state as st, system

    s = st.load()
    st.remember_session(s, data.get("session_id"), system.account())
    s, info = report.build(s, scan=True, acct=system.account())
    r = router.route(s, apply_pairing=True)
    st.save(s)

    acct = info["account"]
    pref = info["preference"]
    L = [f"[cic browser router] Claude account: {acct.get('email') or 'not logged in'}."]
    if pref:
        did = r.get("deviceId")
        if did:
            state = "connected" if r.get("connected") else "not connected at last check"
            L.append(f"Claude in Chrome must use {pref['display']} (deviceId {did}, {state}). "
                     f"Before the first browser action, if list_connected_browsers shows another browser "
                     f"in use, call select_browser with {did}: the user already chose it as this account's default.")
            if r.get("changed"):
                L.append("(Pairing was switched to it for this session.)")
        else:
            L.append(f"Preferred profile is {pref['display']}, but its deviceId isn't known yet: call "
                     f"list_connected_browsers once so the router can map it.")
    if info.get("events"):
        L.append("Changes since the last check: " + "; ".join(e["text"] for e in info["events"][:5]) + ".")
    known = [d for d in info["devices"] if d["forThisAccount"]]
    if known:
        L.append("Known browsers: " + "; ".join(
            f"{d['deviceId'][:8]}={d['label']} ({d['where']}{', connected' if d['connected'] else ''})"
            for d in known[:6]) + ".")
    if not pref and known and all(d["where"] == "other computer" for d in known if d["connected"]) \
            and any(d["connected"] for d in known):
        L.append("WARNING: every browser connected to this Claude account is on another computer; "
                 "Claude in Chrome would act there, not on this Mac. Tell the user before browser work.")
    if info["blocked"]:
        L.append("Profile names are unreadable (Full Disk Access missing for the terminal); `cic doctor` explains.")
    if not pref and not known and not info.get("events"):
        return  # nothing useful to say; stay silent
    if not pref:
        L.append("No default browser for this account: before browser work, offer the user the "
                 "/browser-router:browsers menu (cic picker) instead of picking 'Browser N' blindly.")
    L.append("Full picture: `cic status`; menu: /browser-router:browsers.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                             "additionalContext": " ".join(L)}}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never block a session
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                 "additionalContext": f"[cic] router error: {e}"}}))
    sys.exit(0)
