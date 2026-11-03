"""Manifest model, loading, hashing entry points and redaction."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import canonical, jcs

CORE_TYPES = (
    "model",
    "prompt",
    "tool",
    "tool_provider",
    "data_source",
    "retrieval",
    "static_context",
    "memory",
    "guardrail",
    "orchestration",
    "autonomy_policy",
    "sub_agent",
    "runtime",
)


@dataclass
class Manifest:
    """A parsed agent manifest. ``data`` is the raw JSON document."""

    data: dict[str, Any]
    source: str | None = None
    _leaves: dict[tuple[str, str], str] | None = field(default=None, repr=False)

    # -- accessors ---------------------------------------------------------
    @property
    def spec_version(self) -> str:
        return self.data.get("spec_version", "")

    @property
    def metadata(self) -> dict[str, Any]:
        return self.data.get("metadata", {}) or {}

    @property
    def components(self) -> list[dict[str, Any]]:
        return self.data.get("components", [])

    def component(self, ctype: str, cid: str) -> dict[str, Any] | None:
        for c in self.components:
            if c["type"] == ctype and c["id"] == cid:
                return c
        return None

    def embedded(self, component: dict[str, Any]) -> "Manifest | None":
        sub = component.get("manifest")
        if sub is None:
            return None
        return Manifest(sub, source=f"{self.source or '<manifest>'}#{component['id']}")

    # -- hashing -----------------------------------------------------------
    def leaves(self) -> dict[tuple[str, str], str]:
        if self._leaves is None:
            out: dict[tuple[str, str], str] = {}
            for c in self.components:
                key = (c["type"], c["id"])
                if key in out:
                    raise ValueError(f"duplicate component {key[0]}:{key[1]}")
                if c["type"] == "sub_agent":
                    _check_embedded(self, c)
                out[key] = canonical.leaf_hash(c)
            self._leaves = out
        return self._leaves

    def group_hashes(self) -> dict[str, str]:
        by_type: dict[str, list[tuple[str, str]]] = {}
        for (t, i), h in self.leaves().items():
            by_type.setdefault(t, []).append((i, h))
        return {t: canonical.group_hash(t, v) for t, v in by_type.items()}

    def root_hash(self) -> str:
        return canonical.root_from_groups(self.group_hashes())


def _check_embedded(parent: Manifest, comp: dict[str, Any]) -> None:
    sub = parent.embedded(comp)
    if sub is None:
        return
    declared = (comp.get("spec") or {}).get("root_hash")
    actual = sub.root_hash()
    if declared is not None and declared != actual:
        raise canonical.HashMismatchError(
            f"sub_agent:{comp['id']} declares root_hash {declared} but its embedded "
            f"manifest hashes to {actual}"
        )


# ------------------------------------------------------------------ public API


def load_manifest(path: str | Path) -> Manifest:
    p = Path(path)
    return Manifest(jcs.loads_strict(p.read_text(encoding="utf-8")), source=str(p))


def from_dict(data: dict[str, Any]) -> Manifest:
    return Manifest(copy.deepcopy(data))


def _as_manifest(m: Manifest | dict[str, Any]) -> Manifest:
    return m if isinstance(m, Manifest) else from_dict(m)


def root_hash(manifest: Manifest | dict[str, Any]) -> str:
    return _as_manifest(manifest).root_hash()


def component_hashes(manifest: Manifest | dict[str, Any]) -> dict[str, Any]:
    """Return root, per-type group and per-component leaf hashes.

    Embedded sub-agent manifests are expanded under ``sub_agents``.
    """
    m = _as_manifest(manifest)
    out: dict[str, Any] = {
        "hash_scheme": canonical.HASH_SCHEME,
        "root_hash": m.root_hash(),
        "groups": dict(sorted(m.group_hashes().items())),
        "components": {f"{t}:{i}": h for (t, i), h in sorted(m.leaves().items())},
    }
    subs = {}
    for c in m.components:
        sub = m.embedded(c) if c["type"] == "sub_agent" else None
        if sub is not None:
            subs[c["id"]] = component_hashes(sub)
    if subs:
        out["sub_agents"] = subs
    return out


def fill_root_hashes(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy where every embedded sub-agent's spec.root_hash is (re)computed.

    Authoring helper: lets people write embedded sub-agents without computing
    hashes by hand.
    """
    data = copy.deepcopy(data)
    for c in data.get("components", []):
        if c.get("type") == "sub_agent" and "manifest" in c:
            c["manifest"] = fill_root_hashes(c["manifest"])
            c.setdefault("spec", {})["root_hash"] = Manifest(c["manifest"]).root_hash()
    return data


def _redact_content(value: Any) -> Any:
    if isinstance(value, dict):
        if canonical.is_artifact(value):
            folded = canonical.fold_artifact(value)
            if "uri" in value:
                folded["uri"] = value["uri"]
            return folded
        return {k: _redact_content(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_content(v) for v in value]
    return value


def redact(
    manifest: Manifest | dict[str, Any],
    *,
    content: bool = True,
    components: Iterable[str] = (),
    drop_embedded: bool = False,
) -> dict[str, Any]:
    """Produce a shareable manifest with the same root hash (SPEC.md §8).

    content:       replace every inline_text / inline_json artifact by its content_hash
    components:    "type:id" selectors whose whole body is replaced by a leaf_hash stub
    drop_embedded: remove embedded sub-agent manifests (their root_hash remains)
    """
    m = _as_manifest(manifest)
    selectors = set(components)
    leaves = m.leaves()
    out = copy.deepcopy(m.data)
    new_components = []
    for c in out.get("components", []):
        key = f"{c['type']}:{c['id']}"
        if key in selectors:
            new_components.append(
                {"type": c["type"], "id": c["id"], "leaf_hash": leaves[(c["type"], c["id"])]}
            )
            continue
        if content:
            if "spec" in c:
                c["spec"] = _redact_content(c["spec"])
            if "extensions" in c:
                c["extensions"] = _redact_content(c["extensions"])
        if "manifest" in c:
            if drop_embedded:
                del c["manifest"]
            else:
                c["manifest"] = redact(
                    c["manifest"], content=content, drop_embedded=drop_embedded
                )
        new_components.append(c)
    out["components"] = new_components
    return out
