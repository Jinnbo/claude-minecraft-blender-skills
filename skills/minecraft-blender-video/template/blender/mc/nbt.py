"""Minimal big-endian NBT reader (gzip structure files from the client jar)."""
import gzip
import struct


def _read(buf, pos, tag):
    if tag == 1:
        return struct.unpack_from('>b', buf, pos)[0], pos + 1
    if tag == 2:
        return struct.unpack_from('>h', buf, pos)[0], pos + 2
    if tag == 3:
        return struct.unpack_from('>i', buf, pos)[0], pos + 4
    if tag == 4:
        return struct.unpack_from('>q', buf, pos)[0], pos + 8
    if tag == 5:
        return struct.unpack_from('>f', buf, pos)[0], pos + 4
    if tag == 6:
        return struct.unpack_from('>d', buf, pos)[0], pos + 8
    if tag == 7:
        n = struct.unpack_from('>i', buf, pos)[0]
        return bytes(buf[pos + 4:pos + 4 + n]), pos + 4 + n
    if tag == 8:
        n = struct.unpack_from('>H', buf, pos)[0]
        return buf[pos + 2:pos + 2 + n].decode('utf-8', 'replace'), pos + 2 + n
    if tag == 9:
        sub, n = struct.unpack_from('>bi', buf, pos)
        pos += 5
        out = []
        for _ in range(n):
            v, pos = _read(buf, pos, sub)
            out.append(v)
        return out, pos
    if tag == 10:
        out = {}
        while True:
            t = buf[pos]
            pos += 1
            if t == 0:
                return out, pos
            n = struct.unpack_from('>H', buf, pos)[0]
            name = buf[pos + 2:pos + 2 + n].decode('utf-8', 'replace')
            pos += 2 + n
            out[name], pos = _read(buf, pos, t)
    if tag == 11:
        n = struct.unpack_from('>i', buf, pos)[0]
        return list(struct.unpack_from(f'>{n}i', buf, pos + 4)), pos + 4 + 4 * n
    if tag == 12:
        n = struct.unpack_from('>i', buf, pos)[0]
        return list(struct.unpack_from(f'>{n}q', buf, pos + 4)), pos + 4 + 8 * n
    raise ValueError(f'bad NBT tag {tag} at {pos}')


def load(path):
    raw = open(path, 'rb').read()
    try:
        raw = gzip.decompress(raw)
    except OSError:
        pass
    assert raw[0] == 10, 'root must be a compound'
    n = struct.unpack_from('>H', raw, 1)[0]
    val, _ = _read(raw, 3 + n, 10)
    return val
