"""Which Claude account a session's Claude in Chrome link really uses.

A session keeps the login it started with for its browser link, even after `claude auth login`
elsewhere (and, it appears, after /login inside it). So the login on disk is not evidence. The
session's own list_connected_browsers result is: each device belongs to exactly one account.
"""


def _owners(s, did, live_identity):
    """Accounts that device `did` can belong to. Live extension sign-in wins over history."""
    d = s.get("devices", {}).get(did, {})
    prof = d.get("profile") or {}
    org = live_identity.get((prof.get("browser"), prof.get("dir"))) if prof else None
    if org:
        return {k for k, a in s.get("accounts", {}).items() if a.get("orgId") == org}
    return {k for k, lst in s.get("lists", {}).items() if did in lst.get("ids", [])}


def infer(s, device_ids, live_identity):
    """The single account consistent with all known devices in the list, else None.
    live_identity: {(browser, profile dir): orgId the extension is signed in as now}."""
    cands = None
    for did in device_ids:
        owners = _owners(s, did, live_identity)
        if not owners:
            continue  # a device we have never seen says nothing
        cands = owners if cands is None else cands & owners
    if not cands or len(cands) != 1:
        return None
    key = next(iter(cands))
    a = s.get("accounts", {}).get(key, {})
    return {"key": key, "email": a.get("email"), "orgId": a.get("orgId")}


def live_identity(profiles):
    """{(browser, dir): orgId} from profiles built by report.build (p["signedIn"])."""
    return {(p["browser"], p["dir"]): (p.get("signedIn") or {}).get("orgId")
            for p in profiles if (p.get("signedIn") or {}).get("orgId")}
