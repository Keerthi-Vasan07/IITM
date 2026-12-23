"""Small pure helpers shared across the backend."""
from __future__ import annotations

import re
from typing import Any

_NUM_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)$")
_IPV4_RE = re.compile(r"^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$")
_ID_RE = re.compile(r"^(\D*)(\d+)$")


def natural_key(identifier: str):
    """Sort key so that MACHINE0002 < MACHINE0010 and results are deterministic."""
    m = _ID_RE.match(identifier or "")
    if m:
        return (m.group(1), int(m.group(2)), identifier)
    return (identifier or "", 0, identifier or "")


def is_missing(value: Any) -> bool:
    """Explicit null rule: None, '' / whitespace-only text and empty lists are missing."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) == 0
    return False


def to_number(value: Any):
    """Strict numeric parse.  Returns float or None.

    Accepts ints/floats and *purely numeric* strings ('750.0').  Text such as
    '128 GB' or 'Node 2' is NOT silently coerced - it returns None so the
    record is reported as excluded rather than guessed at.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    if isinstance(value, str):
        t = value.strip().replace(",", "") if re.match(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$", value.strip()) else value.strip()
        if _NUM_RE.match(t):
            return float(t)
    return None


def clean_number(x):
    """JSON-friendly number: integral floats become ints, others are rounded."""
    if x is None:
        return None
    if isinstance(x, bool):
        return x
    if isinstance(x, int):
        return x
    if float(x).is_integer():
        return int(x)
    return round(float(x), 4)


def norm_text(value: Any) -> str:
    """Case-folded, whitespace-collapsed text used for comparisons."""
    return re.sub(r"\s+", " ", str(value).strip()).casefold()


def alnum_key(value: Any) -> str:
    """Punctuation/space-insensitive key (used only for *resolution*, never merging)."""
    return re.sub(r"[^0-9a-z]", "", str(value).casefold())


def token_key(value: Any) -> str:
    """Order-insensitive token key, e.g. 'PDU2-ZG' and 'ZG-Pdu2' share one."""
    toks = re.findall(r"[0-9a-z]+", str(value).casefold())
    return "|".join(sorted(toks))


def is_ipv4(value: Any) -> bool:
    return isinstance(value, str) and bool(_IPV4_RE.match(value.strip()))
