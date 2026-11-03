"""Schema and semantic validation."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

import jsonschema

from . import canonical
from .manifest import Manifest, _as_manifest

_REPO_ROOT = Path(__file__).resolve().parent.parent


class ValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("manifest is invalid:\n  - " + "\n  - ".join(errors))


def _data_file(*parts: str) -> Any:
    """Load a JSON file shipped in the wheel (agent_manifest/_data) or the repo root."""
    try:
        res = resources.files("agent_manifest").joinpath("_data", *parts)
        if res.is_file():
            return json.loads(res.read_text(encoding="utf-8"))
    except (FileNotFoundError, ModuleNotFoundError):  # pragma: no cover
        pass
    return json.loads((_REPO_ROOT.joinpath(*parts)).read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def manifest_schema() -> dict[str, Any]:
    return _data_file("schema", "agent-manifest.schema.json")


@lru_cache(maxsize=None)
def policy_schema() -> dict[str, Any]:
    return _data_file("schema", "change-policy.schema.json")


def _schema_errors(instance: Any, schema: dict[str, Any], prefix: str = "") -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
    errs = []
    for e in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in e.absolute_path)
        errs.append(f"{prefix}{path or '<root>'}: {e.message[:300]}")
    return errs


_REF_FIELDS = {
    # component type -> list of (spec path, target type, is_list)
    "tool": [(("provider_ref",), "tool_provider", False)],
    "retrieval": [
        (("sources",), "data_source", True),
        (("embedding_model_ref",), "model", False),
        (("reranker_model_ref",), "model", False),
    ],
    "guardrail": [(("classifier_model_ref",), "model", False)],
    "prompt": [(("applies_to",), "model", True)],
}


def _get(d: dict[str, Any], path: tuple[str, ...]) -> Any:
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def _semantic_errors(m: Manifest, prefix: str = "") -> list[str]:
    errs: list[str] = []
    seen: set[tuple[str, str]] = set()
    ids_by_type: dict[str, set[str]] = {}
    for c in m.components:
        key = (c["type"], c["id"])
        if key in seen:
            errs.append(f"{prefix}duplicate component {key[0]}:{key[1]}")
        seen.add(key)
        ids_by_type.setdefault(c["type"], set()).add(c["id"])
    for c in m.components:
        spec = c.get("spec")
        label = f"{prefix}{c['type']}:{c['id']}"
        if spec is None:
            continue
        for path, target, is_list in _REF_FIELDS.get(c["type"], []):
            val = _get(spec, path)
            if val is None:
                continue
            for ref in val if is_list else [val]:
                if ref not in ids_by_type.get(target, set()):
                    errs.append(f"{label}: {'.'.join(path)} references unknown {target}:{ref}")
        if c["type"] == "tool" and spec.get("source") == "mcp" and "provider_ref" not in spec:
            errs.append(f"{label}: tools with source 'mcp' MUST set provider_ref")
        try:
            canonical.leaf_hash(c)
        except ValueError as exc:
            errs.append(f"{label}: {exc}")
        if c["type"] == "sub_agent" and "manifest" in c:
            sub = m.embedded(c)
            assert sub is not None
            errs.extend(_semantic_errors(sub, prefix=f"{label}/"))
            if not errs:
                try:
                    actual = sub.root_hash()
                    if spec.get("root_hash") != actual:
                        errs.append(
                            f"{label}: spec.root_hash {spec.get('root_hash')} does not match "
                            f"embedded manifest root {actual}"
                        )
                except ValueError as exc:
                    errs.append(f"{label}: {exc}")
    return errs


def validation_errors(manifest: Manifest | dict[str, Any]) -> list[str]:
    m = _as_manifest(manifest)
    errs = _schema_errors(m.data, manifest_schema())
    if errs:
        return errs
    return _semantic_errors(m)


def validate(manifest: Manifest | dict[str, Any]) -> None:
    """Raise ValidationError if the manifest violates the schema or semantic rules."""
    errs = validation_errors(manifest)
    if errs:
        raise ValidationError(errs)


def validate_policy(policy: dict[str, Any]) -> None:
    errs = _schema_errors(policy, policy_schema())
    if errs:
        raise ValidationError(errs)
