"""Python implementation of RPM's version ordering (rpmvercmp)."""
from functools import cmp_to_key

_DIGITS = "0123456789"
_ALPHA = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def vercmp(a, b):
    if a == b:
        return 0
    i = j = 0
    while i < len(a) or j < len(b):
        while i < len(a) and a[i] not in _DIGITS + _ALPHA + "~^":
            i += 1
        while j < len(b) and b[j] not in _DIGITS + _ALPHA + "~^":
            j += 1
        ca, cb = a[i:i + 1], b[j:j + 1]
        if ca == "~" or cb == "~":
            if ca != "~":
                return 1
            if cb != "~":
                return -1
            i, j = i + 1, j + 1
            continue
        if ca == "^" or cb == "^":
            if not ca:
                return -1
            if not cb:
                return 1
            if ca != "^":
                return 1
            if cb != "^":
                return -1
            i, j = i + 1, j + 1
            continue
        if not (ca and cb):
            break
        numeric = ca in _DIGITS
        charset = _DIGITS if numeric else _ALPHA
        si, sj = i, j
        while i < len(a) and a[i] in charset:
            i += 1
        while j < len(b) and b[j] in charset:
            j += 1
        x, y = a[si:i], b[sj:j]
        if not y:
            return 1 if numeric else -1
        if numeric:
            x, y = x.lstrip("0"), y.lstrip("0")
            if len(x) != len(y):
                return 1 if len(x) > len(y) else -1
        if x != y:
            return 1 if x > y else -1
    if i >= len(a) and j >= len(b):
        return 0
    return 1 if i < len(a) else -1


def evr_cmp(a, b):
    """Compare (epoch, version, release) tuples."""
    if int(a[0]) != int(b[0]):
        return 1 if int(a[0]) > int(b[0]) else -1
    return vercmp(a[1], b[1]) or vercmp(a[2], b[2])


version_key = cmp_to_key(vercmp)
evr_key = cmp_to_key(evr_cmp)
