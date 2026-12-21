"""Canonicalization and Merkle hashing (SPEC.md §5).

Hashing is deliberately schema-independent: an implementation needs only the
generic rules below (artifact folding, string-set sorting, null removal, NFC)
plus RFC 8785, so manifests from newer minor spec versions still hash
identically in older implementations.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any, Iterable

from . import jcs

HASH_SCHEME = "agentsum-1"
ALGORITHM = "sha256"

LEAF_TAG = b"agentsum-1/leaf\x00"
GROUP_TAG = b"agentsum-1/group\x00"
ROOT_TAG = b"agentsum-1/root\x00"

HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

INLINE_TEXT = "inline_text"
INLINE_JSON = "inline_json"
CONTENT_HASH = "content_hash"
DECLARED_REF = "declared_ref"
LOCATOR_KEYS = frozenset({"uri"})


class HashMismatchError(ValueError):
    """A supplied hash does not match the content it claims to commit to."""


def sha256_tagged(data: bytes) -> str:
    return f"{ALGORITHM}:{hashlib.sha256(data).hexdigest()}"


# --------------------------------------------------------------------------- text


def normalize_text(text: str) -> str:
    """Text-artifact normalization (SPEC.md §5.3).

    1. strip a leading U+FEFF byte-order mark
    2. CRLF and lone CR -> LF
    3. Unicode NFC
    No other whitespace is altered.
    """
    if text.startswith("﻿"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", text)


def text_content_hash(text: str) -> str:
    return sha256_tagged(normalize_text(text).encode("utf-8"))


def json_content_hash(value: Any) -> str:
    return sha256_tagged(jcs.dumps(value))


def is_artifact(obj: Any) -> bool:
    return isinstance(obj, dict) and any(
        k in obj for k in (INLINE_TEXT, INLINE_JSON, CONTENT_HASH, DECLARED_REF)
    )


def fold_artifact(obj: dict[str, Any]) -> dict[str, Any]:
    """Replace inline content by its content hash and drop locators."""
    computed: str | None = None
    if INLINE_TEXT in obj and INLINE_JSON in obj:
        raise ValueError("artifact cannot carry both inline_text and inline_json")
    if INLINE_TEXT in obj:
        if not isinstance(obj[INLINE_TEXT], str):
            raise ValueError("inline_text must be a string")
        computed = text_content_hash(obj[INLINE_TEXT])
    elif INLINE_JSON in obj:
        computed = json_content_hash(obj[INLINE_JSON])
    declared = obj.get(CONTENT_HASH)
    if declared is not None and not (isinstance(declared, str) and HASH_RE.match(declared)):
        raise ValueError(f"malformed content_hash {declared!r}")
    if computed is not None and declared is not None and computed != declared:
        raise HashMismatchError(
            f"content_hash {declared} does not match inline content ({computed})"
        )
    out: dict[str, Any] = {}
    for k, v in obj.items():
        if k in (INLINE_TEXT, INLINE_JSON) or k in LOCATOR_KEYS or v is None:
            continue
        out[_nfc(k)] = _canon(v)
    if computed is not None:
        out[CONTENT_HASH] = computed
    return out


# ---------------------------------------------------------------------- generic


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _canon(value: Any) -> Any:
    if isinstance(value, dict):
        if is_artifact(value):
            return fold_artifact(value)
        return {_nfc(k): _canon(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        items = [_canon(v) for v in value]
        if items and all(isinstance(i, str) for i in items):
            # Arrays consisting only of strings are sets (SPEC.md §5.2 rule 3).
            return sorted(set(items), key=jcs._utf16_key)
        return items
    if isinstance(value, str):
        return _nfc(value)
    return value


def canonical_value(value: Any) -> Any:
    """Apply the generic canonicalization rules to a JSON value."""
    return _canon(value)


# ----------------------------------------------------------------------- merkle


def leaf_body(component: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {
        "type": component["type"],
        "id": component["id"],
        "spec": canonical_value(component.get("spec", {})),
    }
    ext = component.get("extensions")
    if ext:
        body["extensions"] = canonical_value(ext)
    return body


def leaf_hash(component: dict[str, Any]) -> str:
    """Leaf hash of a component; for a redacted component, its published leaf_hash."""
    published = component.get("leaf_hash")
    if "spec" not in component:
        if not (isinstance(published, str) and HASH_RE.match(published)):
            raise ValueError(
                f"component {component.get('type')}:{component.get('id')} has neither "
                "spec nor a valid leaf_hash"
            )
        return published
    computed = sha256_tagged(LEAF_TAG + jcs.dumps(leaf_body(component)))
    if published is not None and published != computed:
        raise HashMismatchError(
            f"leaf_hash of {component['type']}:{component['id']} is {published} "
            f"but content hashes to {computed}"
        )
    return computed


def group_hash(component_type: str, leaves: Iterable[tuple[str, str]]) -> str:
    entries = sorted(({"id": i, "hash": h} for i, h in leaves), key=lambda e: e["id"])
    body = {"type": component_type, "leaves": entries}
    return sha256_tagged(GROUP_TAG + jcs.dumps(body))


def root_from_groups(groups: dict[str, str]) -> str:
    body = {
        "hash_scheme": HASH_SCHEME,
        "groups": [{"type": t, "hash": groups[t]} for t in sorted(groups)],
    }
    return sha256_tagged(ROOT_TAG + jcs.dumps(body))
