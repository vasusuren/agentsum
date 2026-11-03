"""RFC 8785 JSON Canonicalization Scheme (JCS).

Self-contained implementation so the reference library has no canonicalization
dependency. Covers the full RFC: I-JSON value restrictions, ECMAScript number
serialization, minimal string escaping and UTF-16 code-unit key ordering.
"""

from __future__ import annotations

import json
import math
from decimal import Decimal
from typing import Any

__all__ = ["CanonicalizationError", "canonicalize", "dumps", "loads_strict"]

_MAX_SAFE_INT = 2**53


class CanonicalizationError(ValueError):
    """Raised when a value cannot be represented in I-JSON / JCS."""


def _utf16_key(s: str) -> bytes:
    # Byte order of UTF-16BE equals UTF-16 code-unit order (RFC 8785 §3.2.3).
    try:
        return s.encode("utf-16-be")
    except UnicodeEncodeError as exc:  # lone surrogate
        raise CanonicalizationError(f"invalid string {s!r}") from exc


def _serialize_string(s: str) -> str:
    out = ['"']
    for ch in s:
        cp = ord(ch)
        if 0xD800 <= cp <= 0xDFFF:
            raise CanonicalizationError("lone surrogate in string")
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif cp < 0x20:
            out.append(
                {
                    0x08: "\\b",
                    0x09: "\\t",
                    0x0A: "\\n",
                    0x0C: "\\f",
                    0x0D: "\\r",
                }.get(cp, f"\\u{cp:04x}")
            )
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _serialize_float(v: float) -> str:
    """ECMAScript Number.prototype.toString for finite doubles (ECMA-262 §7.1.12.1)."""
    if math.isnan(v) or math.isinf(v):
        raise CanonicalizationError("NaN and Infinity are not valid JSON numbers")
    if v == 0:
        return "0"  # also covers -0
    if v < 0:
        return "-" + _serialize_float(-v)
    # Python's repr yields the shortest round-tripping digit string, as ECMAScript requires.
    _, digit_tuple, exponent = Decimal(repr(v)).as_tuple()
    digits = "".join(map(str, digit_tuple)).lstrip("0")
    stripped = digits.rstrip("0")
    exponent += len(digits) - len(stripped)
    digits = stripped
    k = len(digits)
    n = exponent + k  # value = 0.<digits> * 10**n
    if k <= n <= 21:
        return digits + "0" * (n - k)
    if 0 < n <= 21:
        return digits[:n] + "." + digits[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + digits
    e = n - 1
    sign = "+" if e >= 0 else "-"
    head = digits[0] + ("." + digits[1:] if k > 1 else "")
    return f"{head}e{sign}{abs(e)}"


def _serialize(v: Any, out: list[str]) -> None:
    if v is None:
        out.append("null")
    elif v is True:
        out.append("true")
    elif v is False:
        out.append("false")
    elif isinstance(v, int):
        # JCS models every number as an IEEE-754 double (RFC 8785 §3.2.2.3).
        out.append(str(v) if abs(v) <= _MAX_SAFE_INT else _serialize_float(float(v)))
    elif isinstance(v, float):
        out.append(_serialize_float(v))
    elif isinstance(v, str):
        out.append(_serialize_string(v))
    elif isinstance(v, (list, tuple)):
        out.append("[")
        for i, item in enumerate(v):
            if i:
                out.append(",")
            _serialize(item, out)
        out.append("]")
    elif isinstance(v, dict):
        for key in v:
            if not isinstance(key, str):
                raise CanonicalizationError(f"object key {key!r} is not a string")
        out.append("{")
        for i, key in enumerate(sorted(v, key=_utf16_key)):
            if i:
                out.append(",")
            out.append(_serialize_string(key))
            out.append(":")
            _serialize(v[key], out)
        out.append("}")
    else:
        raise CanonicalizationError(f"unsupported type {type(v).__name__}")


def canonicalize(value: Any) -> str:
    """Return the RFC 8785 canonical JSON text for ``value``."""
    out: list[str] = []
    _serialize(value, out)
    return "".join(out)


def dumps(value: Any) -> bytes:
    """Return the RFC 8785 canonical form encoded as UTF-8 bytes."""
    return canonicalize(value).encode("utf-8")


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise CanonicalizationError(f"duplicate object key {k!r}")
        obj[k] = v
    return obj


def _reject_constant(name: str) -> Any:
    raise CanonicalizationError(f"{name} is not valid JSON")


def loads_strict(text: str | bytes) -> Any:
    """Parse JSON, rejecting duplicate keys and NaN/Infinity (I-JSON, RFC 7493)."""
    return json.loads(
        text, object_pairs_hook=_reject_duplicates, parse_constant=_reject_constant
    )
