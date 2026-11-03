"""Reference implementation of the Agent Manifest specification v0.1.

Public API::

    load_manifest(path) -> Manifest
    validate(manifest)
    component_hashes(manifest) -> dict
    root_hash(manifest) -> str
    diff(a, b) -> ManifestDiff
    classify(diff, policy) -> TierResult
    redact(manifest, ...) -> dict
"""

from .canonical import HASH_SCHEME, HashMismatchError, normalize_text, text_content_hash, json_content_hash
from .diff import ComponentChange, Facet, FieldChange, ManifestDiff, diff
from .manifest import Manifest, component_hashes, fill_root_hashes, from_dict, load_manifest, redact, root_hash
from .policy import Reason, TierResult, classify, load_policy
from .validate import ValidationError, validate, validation_errors

SPEC_VERSION = "0.1"
__version__ = "0.1.0"

__all__ = [
    "HASH_SCHEME",
    "SPEC_VERSION",
    "ComponentChange",
    "Facet",
    "FieldChange",
    "HashMismatchError",
    "Manifest",
    "ManifestDiff",
    "Reason",
    "TierResult",
    "ValidationError",
    "classify",
    "component_hashes",
    "diff",
    "fill_root_hashes",
    "from_dict",
    "json_content_hash",
    "load_manifest",
    "load_policy",
    "normalize_text",
    "redact",
    "root_hash",
    "text_content_hash",
    "validate",
    "validation_errors",
]
