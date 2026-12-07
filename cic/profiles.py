"""Browser profiles by *name* (from Local State), plus whether Claude in Chrome is installed."""
import json
import os

from . import EXT_IDS, safe
from .browsers import list_browsers


class NoAccess(Exception):
    """macOS privacy protection blocked reading browser data (grant Full Disk Access)."""


def _local_state(data_dir):
    path = os.path.join(data_dir, "Local State")
    try:
        with open(path) as f:
            return json.load(f)
    except PermissionError as e:
        raise NoAccess(path) from e
    except FileNotFoundError:
        return None


def _has_ext(profile_path):
    for ext in EXT_IDS:
        try:
            if os.path.isdir(os.path.join(profile_path, "Extensions", ext)):
                return ext
        except PermissionError:
            return None
    return None


def display(browser_label, name, email=None):
    s = f"{browser_label} · {safe(name, 40)}"
    return f"{s} ({safe(email, 60)})" if email else s


def browser_profiles(b):
    """Profiles of one browser dict. Returns (profiles, access_ok)."""
    try:
        ls = _local_state(b["dataDir"])
    except NoAccess:
        return [], False
    if not ls:
        return [], True
    p = ls.get("profile", {})
    cache = p.get("info_cache", {})
    last_used = p.get("last_used")
    active = set(p.get("last_active_profiles") or [])
    out = []
    for d, v in cache.items():
        path = os.path.join(b["dataDir"], d)
        email = v.get("user_name") or None
        name = v.get("name") or d
        ext = _has_ext(path)
        out.append({
            "browser": b["key"], "browserLabel": b["label"], "dir": d, "path": path,
            "name": name, "email": email, "gaiaName": v.get("gaia_name") or None,
            "display": display(b["label"], name, email),
            "extension": ext, "hasExtension": bool(ext),
            "lastUsed": d == last_used, "openNow": d in active and b["running"],
            "activeTime": v.get("active_time"),
        })
    out.sort(key=lambda x: (not x["hasExtension"], -(x["activeTime"] or 0)))
    return out, True


def all_profiles():
    """Returns (profiles, blocked_browser_labels)."""
    profiles, blocked = [], []
    for b in list_browsers():
        ps, ok = browser_profiles(b)
        if not ok:
            blocked.append(b["label"])
        profiles.extend(ps)
    return profiles, blocked


def find(query, profiles=None):
    """Match a profile by dir, name, email or display (case-insensitive substring)."""
    profiles = profiles if profiles is not None else all_profiles()[0]
    q = query.lower().strip()
    exact = [p for p in profiles if q in (p["dir"].lower(), p["name"].lower(), (p["email"] or "").lower(), p["display"].lower())]
    if exact:
        return exact
    return [p for p in profiles if q in p["display"].lower() or q in p["dir"].lower()]
