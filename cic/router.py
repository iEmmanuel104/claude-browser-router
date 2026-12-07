"""Per-Claude-account browser preference and the pairedDeviceId switch."""
import json
import os
import shutil
import tempfile
import time

from . import CLAUDE_JSON
from .devices import device_label
from .system import account


def get_pref(state, acct=None):
    acct = acct or account()
    return state["prefs"].get(acct["key"]) if acct.get("key") else None


def set_pref(state, profile, acct=None):
    acct = acct or account()
    if not acct.get("key"):
        raise RuntimeError("No Claude account is logged in (run `claude auth login`).")
    state["prefs"][acct["key"]] = {
        "email": acct["email"], "browser": profile["browser"], "dir": profile["dir"],
        "name": profile["name"], "display": profile["display"], "setAt": int(time.time()),
    }
    return state["prefs"][acct["key"]]


def set_pref_device(state, did, label, acct=None):
    acct = acct or account()
    if not acct.get("key"):
        raise RuntimeError("No Claude account is logged in (run `claude auth login`).")
    state["prefs"][acct["key"]] = {"email": acct["email"], "deviceId": did, "display": label,
                                   "browser": None, "dir": None, "setAt": int(time.time())}
    return state["prefs"][acct["key"]]


def device_for_pref(state, pref, acct_key=None):
    """deviceId whose mapped profile is the preferred one (connected first, then most recent)."""
    if not pref:
        return None
    if pref.get("deviceId"):
        return pref["deviceId"]
    cands = []
    for did, d in state["devices"].items():
        p = d.get("profile") or {}
        if p.get("browser") == pref["browser"] and p.get("dir") == pref["dir"]:
            mine = (not acct_key) or (acct_key in d.get("accounts", [acct_key]))
            listed = did in ((state.get("lists", {}).get(acct_key) or {}).get("ids", []))
            cands.append((listed, mine, d.get("lastSeen", 0), did))
    if not cands:
        return None
    cands.sort(reverse=True)
    return cands[0][3]


def set_paired_device(did, name):
    """Point Claude Code's Chrome pairing at deviceId. Changes only chromeExtension.*.

    Re-reads right before writing and replaces atomically, so concurrent writes by
    Claude Code lose at most this one key. Keeps ~/.claude.json.cic.bak.
    """
    with open(CLAUDE_JSON) as f:
        raw = f.read()
    cfg = json.loads(raw)
    ce = cfg.get("chromeExtension") or {}
    if ce.get("pairedDeviceId") == did:
        return False
    bak = CLAUDE_JSON + ".cic.bak"
    if not os.path.exists(bak) or time.time() - os.path.getmtime(bak) > 86400:
        shutil.copy2(CLAUDE_JSON, bak)
    ce["pairedDeviceId"] = did
    ce["pairedDeviceName"] = name
    cfg["chromeExtension"] = ce
    d = os.path.dirname(CLAUDE_JSON)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".claude.json.cic.")
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, os.stat(CLAUDE_JSON).st_mode & 0o777)
    os.replace(tmp, CLAUDE_JSON)
    return True


def route(state, apply_pairing=True):
    """Decide the preferred device for the current account. Returns a dict."""
    acct = account()
    pref = get_pref(state, acct)
    did = device_for_pref(state, pref, acct.get("key"))
    changed = False
    if did and apply_pairing:
        try:
            changed = set_paired_device(did, device_label(state, did))
        except Exception as e:  # never break a session over this
            return {"account": acct, "pref": pref, "deviceId": did, "changed": False, "error": str(e)}
    listed = (state.get("lists", {}).get(acct.get("key")) or {}).get("ids", [])
    return {"account": acct, "pref": pref, "deviceId": did, "changed": changed,
            "connected": bool(did and did in listed)}
