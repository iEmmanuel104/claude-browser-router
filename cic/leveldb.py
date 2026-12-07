"""Just enough LevelDB to read Chrome extension storage: the data blocks of .ldb table files,
Snappy-decompressed, so strings stored in compressed blocks can be found. Stdlib only."""
import struct

MAGIC = 0xDB4775248B80FB57


def _varint(buf, pos):
    n = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        n |= (b & 0x7F) << shift
        if b < 0x80:
            return n, pos
        shift += 7


def snappy_decompress(buf):
    """Raw Snappy format (as used by LevelDB blocks)."""
    _, pos = _varint(buf, 0)
    out = bytearray()
    end = len(buf)
    while pos < end:
        tag = buf[pos]
        pos += 1
        kind = tag & 3
        if kind == 0:  # literal
            ln = tag >> 2
            if ln >= 60:
                nb = ln - 59
                ln = int.from_bytes(buf[pos:pos + nb], "little")
                pos += nb
            ln += 1
            out += buf[pos:pos + ln]
            pos += ln
            continue
        if kind == 1:
            ln = ((tag >> 2) & 7) + 4
            off = ((tag >> 5) << 8) | buf[pos]
            pos += 1
        elif kind == 2:
            ln = (tag >> 2) + 1
            off = int.from_bytes(buf[pos:pos + 2], "little")
            pos += 2
        else:
            ln = (tag >> 2) + 1
            off = int.from_bytes(buf[pos:pos + 4], "little")
            pos += 4
        if off <= 0 or off > len(out):
            raise ValueError("bad snappy offset")
        if off >= ln:
            start = len(out) - off
            out += out[start:start + ln]
        else:  # overlapping copy = the last `off` bytes repeated
            pat = bytes(out[-off:])
            out += (pat * (ln // off + 1))[:ln]
    return bytes(out)


def _block(data, offset, size):
    raw = data[offset:offset + size]
    kind = data[offset + size] if offset + size < len(data) else 0
    if kind == 1:
        return snappy_decompress(raw)
    return raw  # 0 = uncompressed (other codecs: left as-is)


def _entries(block):
    """Key/value pairs of a block (prefix-compressed keys)."""
    if len(block) < 4:
        return
    nrest = struct.unpack_from("<I", block, len(block) - 4)[0]
    limit = len(block) - 4 - 4 * nrest
    pos, key = 0, b""
    while 0 <= pos < limit:
        shared, pos = _varint(block, pos)
        non_shared, pos = _varint(block, pos)
        vlen, pos = _varint(block, pos)
        key = key[:shared] + block[pos:pos + non_shared]
        pos += non_shared
        yield key, block[pos:pos + vlen]
        pos += vlen


def table_bytes_cached(path, data):
    """table_bytes() with a disk cache. .ldb tables are immutable once written, so
    (path, size, mtime) identifies the content."""
    import hashlib
    import os
    from . import STATE_DIR
    try:
        st = os.stat(path)
        key = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()
        cdir = os.path.join(STATE_DIR, "ldb-cache")
        cpath = os.path.join(cdir, key)
        if os.path.exists(cpath):
            os.utime(cpath)  # mark as used
            with open(cpath, "rb") as f:
                return f.read()
        out = table_bytes(data)
        os.makedirs(cdir, exist_ok=True)
        import time
        for name in os.listdir(cdir):  # drop entries unused for 7 days (compacted-away tables)
            fp = os.path.join(cdir, name)
            if time.time() - os.path.getmtime(fp) > 7 * 86400:
                os.remove(fp)
        with open(cpath, "wb") as f:
            f.write(out)
        return out
    except OSError:
        return table_bytes(data)


def table_bytes(data):
    """All data-block contents of an .ldb table, decompressed and concatenated.
    Returns b"" when `data` isn't a LevelDB table."""
    if len(data) < 48 or struct.unpack_from("<Q", data, len(data) - 8)[0] != MAGIC:
        return b""
    try:
        foot = data[len(data) - 48:]
        _, p = _varint(foot, 0)
        _, p = _varint(foot, p)          # metaindex handle (unused)
        ioff, p = _varint(foot, p)
        isize, p = _varint(foot, p)      # index handle
        out = []
        for _, handle in _entries(_block(data, ioff, isize)):
            off, q = _varint(handle, 0)
            size, _ = _varint(handle, q)
            out.append(_block(data, off, size))
        return b"\n".join(out)
    except (IndexError, ValueError, struct.error):
        return b""
