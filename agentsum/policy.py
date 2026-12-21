"""Change-tier classification (SPEC.md §7)."""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from . import jcs
from .diff import ManifestDiff
from .validate import _data_file, validate_policy


@dataclass
class Reason:
    tier: int
    rule: str
    facet: str
    path: str
    component_type: str
    component_id: str
    fields: list[str]
    detail: str
    rule_description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "rule": self.rule,
            "facet": self.facet,
            "path": self.path,
            "component_type": self.component_type,
            "component_id": self.component_id,
            "fields": self.fields,
            "detail": self.detail,
            "rule_description": self.rule_description,
        }


@dataclass
class TierResult:
    tier: int
    tier_name: str
    policy_id: str
    policy_version: str
    root_a: str
    root_b: str
    reasons: list[Reason] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "result_format": "agentsum-tier/0.1",
            "tier": self.tier,
            "tier_name": self.tier_name,
            "policy": {"id": self.policy_id, "version": self.policy_version},
            "root_a": self.root_a,
            "root_b": self.root_b,
            "reasons": [r.to_dict() for r in self.reasons],
        }

    def to_text(self) -> str:
        lines = [
            f"Tier {self.tier} — {self.tier_name}   (policy {self.policy_id} {self.policy_version})",
            f"  a: {self.root_a}",
            f"  b: {self.root_b}",
        ]
        if not self.reasons:
            lines.append("  no changes")
        for r in self.reasons:
            lines.append(f"  [T{r.tier}] {r.path}  {r.facet}")
            if r.detail:
                lines.append(f"       {r.detail}")
            lines.append(f"       rule {r.rule}: {r.rule_description}")
        return "\n".join(lines)


def load_policy(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate a policy file; with no path, the default policy."""
    if path is None:
        policy = _data_file("policies", "default.json")
    else:
        policy = jcs.loads_strict(Path(path).read_text(encoding="utf-8"))
    validate_policy(policy)
    return policy


def _match(rule: dict[str, Any], facet: str, path: str) -> bool:
    m = rule["match"]
    if not any(fnmatchcase(facet, p) for p in m["facets"]):
        return False
    paths = m.get("paths")
    return paths is None or any(fnmatchcase(path, p) for p in paths)


def classify(d: ManifestDiff, policy: dict[str, Any] | None = None) -> TierResult:
    """Classify a diff: per facet the highest matching rule; overall the highest facet."""
    policy = policy if policy is not None else load_policy()
    names = {t["level"]: t["name"] for t in policy["tiers"]}
    reasons: list[Reason] = []
    for change in d.changes:
        for facet in change.facets:
            best: dict[str, Any] | None = None
            for rule in policy["rules"]:
                if _match(rule, facet.name, change.path) and (best is None or rule["tier"] > best["tier"]):
                    best = rule
            tier = best["tier"] if best else policy["default_tier"]
            reasons.append(
                Reason(
                    tier=tier,
                    rule=best["id"] if best else "default",
                    facet=facet.name,
                    path=change.path,
                    component_type=change.component_type,
                    component_id=change.component_id,
                    fields=facet.fields,
                    detail=facet.detail,
                    rule_description=(best or {}).get(
                        "description", "No rule matched; policy default tier applied"
                    ),
                )
            )
    reasons.sort(key=lambda r: (-r.tier, r.path, r.facet))
    tier = max((r.tier for r in reasons), default=0)
    return TierResult(
        tier=tier,
        tier_name=names.get(tier, f"Tier {tier}"),
        policy_id=policy["id"],
        policy_version=policy.get("version", policy["policy_version"]),
        root_a=d.root_a,
        root_b=d.root_b,
        reasons=reasons,
    )
