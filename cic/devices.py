"""Map a Claude-in-Chrome deviceId to the browser profile that owns it.

1. scan: look for the deviceId string inside each profile's extension storage
   (Local Extension Settings / IndexedDB / Local Storage, LevelDB files).
2. calibrate: Claude opens https://example.com/#cic-<deviceId> in each device; we find the
   marker in that profile's Sessions files.
"""
import os
import re

from . import EXT_IDS, safe
from .profiles import all_profiles, display

MAX_FILE = 64 * 1024 * 1024


_READ_CACHE = {}


def _read(path):
    """File bytes; for LevelDB .ldb tables also the Snappy-decompressed blocks (keys and ids in
    compressed blocks are invisible to a plain byte search). Memoised per process."""
    try:
        st = os.stat(path)
        ck = (path, st.st_size, st.st_mtime_ns)
    except OSError:
        ck = None
    if ck and ck in _READ_CACHE:
        return _READ_CACHE[ck]
    with open(path, "rb") as f:
        data = f.read()
    if path.endswith(".ldb"):
        from .leveldb import table_bytes_cached
        extra = table_bytes_cached(path, data)
        if extra:
            data += b"\n" + extra
    if ck:
        _READ_CACHE[ck] = data
    return data


def _needles(s):
    return [s.encode(), s.encode("utf-16-le")]


def _storage_dirs(profile):
    p = profile["path"]
    dirs = []
    for ext in EXT_IDS:
        dirs += [
            os.path.join(p, "Local Extension Settings", ext),
            os.path.join(p, "Sync Extension Settings", ext),
            os.path.join(p, "IndexedDB", f"chrome-extension_{ext}_0.indexeddb.leveldb"),
        ]
    dirs.append(os.path.join(p, "Local Storage", "leveldb"))
    return dirs


def _files(d):
    try:
        for root, _, names in os.walk(d):
            for n in names:
                yield os.path.join(root, n)
    except PermissionError:
        return


def _contains(path, needles):
    try:
        if os.path.getsize(path) > MAX_FILE:
            return False
        with open(path, "rb") as f:
            data = f.read()
    except (OSError, PermissionError):
        return False
    return any(n in data for n in needles)


def _search(dirs, needles):
    for d in dirs:
        for f in _files(d):
            if _contains(f, needles):
                return f
    return None


def _profile_ref(p, how, evidence):
    return {"browser": p["browser"], "dir": p["dir"], "name": p["name"], "email": p["email"],
            "display": display(p["browserLabel"], p["name"], p["email"]),
            "mappedBy": how, "evidence": evidence}


def scan(device_ids, profiles=None):
    """deviceId -> profile ref, from extension storage. Only profiles with the extension."""
    profiles = profiles if profiles is not None else all_profiles()[0]
    found = {}
    for p in profiles:
        if not p["hasExtension"]:
            continue
        for did in device_ids:
            if did in found:
                continue
            hit = _search(_storage_dirs(p), _needles(did))
            if hit:
                found[did] = _profile_ref(p, "storage", os.path.relpath(hit, p["path"]))
    return found


def marker(did):
    return f"cic-{did}"


def calibrate_scan(device_ids, profiles=None):
    """deviceId -> profile ref, from the about:blank#cic-<id> marker in Sessions files."""
    profiles = profiles if profiles is not None else all_profiles()[0]
    found = {}
    for p in profiles:
        sess = [os.path.join(p["path"], "Sessions"), os.path.join(p["path"], "Current Session"),
                os.path.join(p["path"], "Current Tabs")]
        for did in device_ids:
            if did in found:
                continue
            needles = _needles(marker(did))
            hit = None
            for s in sess:
                if os.path.isdir(s):
                    hit = _search([s], needles)
                elif os.path.isfile(s) and _contains(s, needles):
                    hit = s
                if hit:
                    break
            if hit:
                found[did] = _profile_ref(p, "calibrate", os.path.relpath(hit, p["path"]))
    return found


def apply(state, found):
    for did, ref in found.items():
        state["devices"].setdefault(did, {})["profile"] = ref


def device_label(state, did):
    d = state["devices"].get(did, {})
    if d.get("label"):
        return safe(d["label"])
    if d.get("profile"):
        return safe(d["profile"]["display"], 110)
    return safe(d.get("reportedName")) or did[:8]


def where(d):
    """'this Mac' / 'other computer' / 'unknown' for a device record."""
    if d.get("remote"):
        return "other computer"
    if d.get("profile"):
        return "this Mac"
    if d.get("onThisComputer") is True:
        return "this Mac"
    if d.get("onThisComputer") is False or d.get("isLocal") is False:
        return "other computer"
    return "likely this Mac"


def accounts_in_storage(profile, accounts):
    """Which known Claude accounts (by orgId / email) appear in a profile's extension storage.
    accounts: {key: {"email":..., "orgId":...}}. LevelDB keeps old values until compaction, so
    this means 'used with', not necessarily 'signed in right now'."""
    blob = b""
    for d in _storage_dirs(profile)[:-1]:  # extension storage only, not site Local Storage
        for f in _files(d):
            try:
                if os.path.getsize(f) <= MAX_FILE:
                    blob += _read(f)
            except OSError:
                pass
    out = []
    for key, a in accounts.items():
        n = 0
        for v in (a.get("orgId"), a.get("email")):
            if v:
                n += sum(blob.count(x) for x in _needles(v))
        if n:
            out.append({"key": key, "email": a.get("email"), "refs": n})
    out.sort(key=lambda x: -x["refs"])
    return out


_UUID_RE = rb"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"


def _last_match(files, pattern):
    """Last match of `pattern` across LevelDB files (newest file, last offset wins) -> (value, mtime)."""
    pat = re.compile(pattern, re.S)
    best = None
    for f in sorted(files, key=os.path.getmtime):
        try:
            data = _read(f)
        except OSError:
            continue
        hits = list(pat.finditer(data))
        if hits:
            best = (hits[-1].group(1).decode("utf-8", "replace"), os.path.getmtime(f))
    return best


def extension_identity(profile, accounts):
    """Who the Claude extension in this profile is signed in as *now*, from its own storage.
    accounts: {key: {"email", "orgId"}} known on this Mac, to turn org ids into emails."""
    files = []
    for ext in EXT_IDS:
        d = os.path.join(profile["path"], "Local Extension Settings", ext)
        try:
            files += [os.path.join(d, f) for f in os.listdir(d) if f.endswith((".log", ".ldb"))]
        except OSError:
            pass
    if not files:
        return None
    org = _last_match(files, rb"lastActiveOrgHint.{0,16}?" + _UUID_RE)
    if not org:  # compressed .ldb blocks can split the key: fall back to the newest known org id
        alts = [m for m in (_last_match(files, b"(" + re.escape(a["orgId"].encode()) + b")")
                            for a in accounts.values() if a.get("orgId")) if m]
        org = max(alts, key=lambda x: x[1]) if alts else None
    name = _last_match(files, rb'bridgeDefaultDisplayName.{0,8}?"([^"\x00]{1,80})"')
    custom = _last_match(files, rb'bridgeDisplayName.{0,8}?"([^"\x00]{1,80})"')
    out = {"orgId": org[0] if org else None, "since": int(org[1]) if org else None,
           "computerName": safe(name[0]) if name else None,
           "connectName": safe(custom[0]) if custom else None,  # the name typed in the Connect dialog
           "email": None}
    if out["orgId"]:
        for a in accounts.values():
            if a.get("orgId") == out["orgId"]:
                out["email"] = a.get("email")
    return out
