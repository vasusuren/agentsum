"""Component-level diff with semantic change facets (SPEC.md §6)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import canonical
from .manifest import Manifest, _as_manifest

# Ordered enumerations (index = rank; higher = more privileged / more permissive)
SIDE_EFFECT = ["none", "read", "read_sensitive", "write_internal", "write_external", "financial", "irreversible"]
CLASSIFICATION = ["public", "internal", "confidential", "restricted"]
APPROVAL = ["none", "human_in_the_loop", "two_person"]  # higher = stricter
MEMORY_MODE = ["none", "session", "persistent"]
MEMORY_SCOPE = ["session", "user", "tenant", "global"]
ENFORCEMENT = ["monitor", "flag", "redact", "block"]  # higher = stricter


def _rank(order: list[str], value: Any, default: int = 0) -> int:
    return order.index(value) if value in order else default


# ------------------------------------------------------------------ data model


@dataclass
class FieldChange:
    field: str
    op: str  # added | removed | changed
    before: Any = None
    after: Any = None
    added_items: list[str] | None = None
    removed_items: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"field": self.field, "op": self.op}
        if self.op != "added":
            d["before"] = self.before
        if self.op != "removed":
            d["after"] = self.after
        if self.added_items is not None:
            d["added_items"] = self.added_items
            d["removed_items"] = self.removed_items
        return d


@dataclass
class Facet:
    name: str
    fields: list[str] = field(default_factory=list)
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"facet": self.name, "fields": self.fields, "detail": self.detail}


@dataclass
class ComponentChange:
    path: str
    component_type: str
    component_id: str
    change: str  # added | removed | modified
    opaque: bool = False
    before_hash: str | None = None
    after_hash: str | None = None
    fields: list[FieldChange] = field(default_factory=list)
    facets: list[Facet] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "path": self.path,
            "component_type": self.component_type,
            "component_id": self.component_id,
            "change": self.change,
            "opaque": self.opaque,
        }
        if self.before_hash:
            d["before_hash"] = self.before_hash
        if self.after_hash:
            d["after_hash"] = self.after_hash
        d["fields"] = [f.to_dict() for f in self.fields]
        d["facets"] = [f.to_dict() for f in self.facets]
        return d


@dataclass
class ManifestDiff:
    root_a: str
    root_b: str
    changes: list[ComponentChange]

    @property
    def identical(self) -> bool:
        return self.root_a == self.root_b

    def to_dict(self) -> dict[str, Any]:
        return {
            "diff_format": "agentsum-diff/0.1",
            "root_a": self.root_a,
            "root_b": self.root_b,
            "identical_root": self.identical,
            "changes": [c.to_dict() for c in self.changes],
        }


# ------------------------------------------------------------- field diffing


def _atomic(v: Any) -> bool:
    return isinstance(v, dict) and ("content_hash" in v or "declared_ref" in v)


def _is_str_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(i, str) for i in v)


def diff_values(a: Any, b: Any, path: str) -> list[FieldChange]:
    if a == b:
        return []
    if isinstance(a, dict) and isinstance(b, dict) and not _atomic(a) and not _atomic(b):
        out: list[FieldChange] = []
        for k in sorted(set(a) | set(b)):
            p = f"{path}.{k}"
            if k not in a:
                out.append(FieldChange(p, "added", after=b[k]))
            elif k not in b:
                out.append(FieldChange(p, "removed", before=a[k]))
            else:
                out.extend(diff_values(a[k], b[k], p))
        return out
    if _is_str_list(a) and _is_str_list(b):
        return [
            FieldChange(
                path,
                "changed",
                before=a,
                after=b,
                added_items=sorted(set(b) - set(a)),
                removed_items=sorted(set(a) - set(b)),
            )
        ]
    return [FieldChange(path, "changed", before=a, after=b)]


class _Ctx:
    """Helper handed to per-type analyzers."""

    def __init__(self, a: dict, b: dict, raw_a: dict, raw_b: dict, fields: list[FieldChange]):
        self.a, self.b, self.raw_a, self.raw_b, self.fields = a, b, raw_a, raw_b, fields
        self.facets: list[Facet] = []

    def under(self, *prefixes: str) -> list[FieldChange]:
        out = []
        for f in self.fields:
            for p in prefixes:
                full = f"spec.{p}"
                if f.field == full or f.field.startswith(full + "."):
                    out.append(f)
                    break
        return out

    def get(self, side: str, dotted: str) -> Any:
        d: Any = self.a if side == "a" else self.b
        for part in dotted.split("."):
            if not isinstance(d, dict):
                return None
            d = d.get(part)
        return d

    def add(self, name: str, fields: list[FieldChange] | list[str], detail: str = "") -> None:
        names = sorted({f if isinstance(f, str) else f.field for f in fields})
        self.facets.append(Facet(name, names, detail))

    def simple(self, name: str, *prefixes: str, detail: str = "") -> None:
        fc = self.under(*prefixes)
        if fc:
            self.add(name, fc, detail or _describe(fc))


def _short(v: Any) -> str:
    if isinstance(v, dict) and "content_hash" in v:
        return v["content_hash"][:19] + "…"
    if isinstance(v, dict) and "declared_ref" in v:
        return v["declared_ref"]
    if isinstance(v, dict) and set(v) >= {"amount", "currency"}:
        per = f"/{v['per']}" if "per" in v else ""
        return f"{v['amount']} {v['currency']}{per}"
    if v is None:
        return "∅"
    if isinstance(v, (dict, list)):
        s = canonical.jcs.canonicalize(v)
        return s if len(s) <= 60 else s[:57] + "…"
    return str(v)


def _describe(fcs: list[FieldChange]) -> str:
    parts = []
    for f in fcs:
        name = f.field.removeprefix("spec.")
        if f.added_items is not None:
            bits = []
            if f.added_items:
                bits.append("+" + ",".join(f.added_items))
            if f.removed_items:
                bits.append("-" + ",".join(f.removed_items))
            parts.append(f"{name}: {' '.join(bits)}")
        elif f.op == "added":
            parts.append(f"{name} added ({_short(f.after)})")
        elif f.op == "removed":
            parts.append(f"{name} removed (was {_short(f.before)})")
        else:
            parts.append(f"{name}: {_short(f.before)} -> {_short(f.after)}")
    return "; ".join(parts)


# --------------------------------------------------------- shared comparators


def _cmp_classification(ctx: _Ctx, key: str, facet_prefix: str) -> None:
    fcs = ctx.under(key)
    if not fcs:
        return
    a, b = ctx.get("a", key) or {}, ctx.get("b", key) or {}
    la, lb = _rank(CLASSIFICATION, a.get("level")), _rank(CLASSIFICATION, b.get("level"))
    ca, cb = set(a.get("categories", [])), set(b.get("categories", []))
    up, down = [], []
    if lb > la:
        up.append(f"level {a.get('level')} -> {b.get('level')}")
    elif lb < la:
        down.append(f"level {a.get('level')} -> {b.get('level')}")
    if cb - ca:
        up.append("categories +" + ",".join(sorted(cb - ca)))
    if ca - cb:
        down.append("categories -" + ",".join(sorted(ca - cb)))
    if up:
        ctx.add(f"{facet_prefix}.escalated", fcs, "; ".join(up))
    if down:
        ctx.add(f"{facet_prefix}.reduced", fcs, "; ".join(down))


def _cmp_set(ctx: _Ctx, key: str, on_add: str | None, on_remove: str | None) -> None:
    fcs = ctx.under(key)
    if not fcs:
        return
    a, b = set(ctx.get("a", key) or []), set(ctx.get("b", key) or [])
    if b - a and on_add:
        ctx.add(on_add, fcs, f"{key} +" + ",".join(sorted(b - a)))
    if a - b and on_remove:
        ctx.add(on_remove, fcs, f"{key} -" + ",".join(sorted(a - b)))


def _cmp_ceiling(a: Any, b: Any, label: str, up: list[str], down: list[str]) -> None:
    """Numeric ceiling where None means unlimited; larger is more permissive."""
    if a == b:
        return
    if b is None:
        up.append(f"{label} removed (was {a})")
    elif a is None:
        down.append(f"{label} added ({b})")
    elif b > a:
        up.append(f"{label} {a} -> {b}")
    else:
        down.append(f"{label} {a} -> {b}")


def _cmp_amount_list(a: list | None, b: list | None, label: str, up: list[str], down: list[str]) -> None:
    def keyed(items: list | None) -> dict:
        return {(i.get("currency"), i.get("per")): i.get("amount") for i in items or []}

    ka, kb = keyed(a), keyed(b)
    for k in sorted(set(ka) | set(kb), key=str):
        cur, per = k
        tag = f"{label} {cur}" + (f"/{per}" if per else "")
        if k in ka and k in kb:
            _cmp_ceiling(ka[k], kb[k], tag, up, down)
        elif k in ka:
            up.append(f"{tag} removed (was {ka[k]})")
        else:
            down.append(f"{tag} added ({kb[k]})")


def _cmp_approval(a: dict | None, b: dict | None, label: str, weak: list[str], strong: list[str], other: list[str]) -> None:
    a, b = a or {"mode": "none"}, b or {"mode": "none"}
    ra, rb = _rank(APPROVAL, a.get("mode")), _rank(APPROVAL, b.get("mode"))
    ta, tb = a.get("threshold"), b.get("threshold")

    def thr(t: dict | None) -> str:
        return f" (≥{t['amount']} {t['currency']})" if t else ""

    desc = f"{label} {a.get('mode')}{thr(ta)} -> {b.get('mode')}{thr(tb)}"
    if rb < ra:
        weak.append(desc)
    elif rb > ra:
        strong.append(desc)
    elif ra > 0 and ta != tb:
        if ta is None:
            weak.append(desc + " [now only above threshold]")
        elif tb is None:
            strong.append(desc + " [now always]")
        elif ta.get("currency") != tb.get("currency"):
            other.append(desc)
        elif tb["amount"] > ta["amount"]:
            weak.append(desc)
        else:
            strong.append(desc)


# ------------------------------------------------------------ type analyzers


def _an_model(ctx: _Ctx) -> None:
    ident = ctx.under("provider", "model_id", "family", "snapshot")
    if ident:
        if ctx.get("a", "provider") != ctx.get("b", "provider"):
            ctx.add("model.provider_changed", ident, _describe(ident))
        elif ctx.get("a", "model_id") != ctx.get("b", "model_id") and not (
            ctx.get("a", "family") is not None and ctx.get("a", "family") == ctx.get("b", "family")
        ):
            ctx.add("model.model_changed", ident, _describe(ident))
        else:
            ctx.add("model.version_bump", ident, _describe(ident))
    ctx.simple("model.parameters_changed", "parameters")
    ctx.simple("model.endpoint_changed", "endpoint")
    ctx.simple("model.role_changed", "role")
    ctx.simple("model.weights_changed", "weights")
    ctx.simple("model.behavior_fingerprint_changed", "behavioral_fingerprint")


_WS = re.compile(r"\s+")


def _an_prompt(ctx: _Ctx) -> None:
    tpl = ctx.under("template", "template_syntax", "variables")
    if tpl:
        ta = (ctx.raw_a.get("template") or {}).get("inline_text")
        tb = (ctx.raw_b.get("template") or {}).get("inline_text")
        only_text = all(f.field.startswith("spec.template") and not f.field.startswith("spec.template_syntax") for f in tpl)
        if (
            only_text
            and isinstance(ta, str)
            and isinstance(tb, str)
            and _WS.sub(" ", canonical.normalize_text(ta)).strip()
            == _WS.sub(" ", canonical.normalize_text(tb)).strip()
        ):
            ctx.add("prompt.template_whitespace_changed", tpl, "whitespace-only template change")
        else:
            ctx.add("prompt.template_changed", tpl, _describe(tpl))
    ctx.simple("prompt.kind_changed", "kind")
    ctx.simple("prompt.applies_to_changed", "applies_to")


def _an_tool(ctx: _Ctx) -> None:
    ctx.simple("tool.identity_changed", "name", "source", "provider_ref")
    ctx.simple("tool.endpoint_changed", "endpoint")
    ctx.simple("tool.implementation_changed", "version", "implementation")
    ctx.simple("tool.interface_changed", "interface.input_schema", "interface.output_schema")
    ctx.simple("tool.description_changed", "interface.description")

    fcs = ctx.under("privileges.side_effect")
    if fcs:
        a, b = ctx.get("a", "privileges.side_effect"), ctx.get("b", "privileges.side_effect")
        name = "escalated" if _rank(SIDE_EFFECT, b) > _rank(SIDE_EFFECT, a) else "reduced"
        ctx.add(f"tool.side_effect.{name}", fcs, f"side_effect {a} -> {b}")
    _cmp_classification(ctx, "privileges.data_access", "tool.data_access")
    _cmp_set(ctx, "privileges.auth_scopes", "tool.auth_scope.escalated", "tool.auth_scope.reduced")
    ctx.simple("tool.principal_changed", "privileges.principal")

    fcs = ctx.under("privileges.limits")
    if fcs:
        la, lb = ctx.get("a", "privileges.limits") or {}, ctx.get("b", "privileges.limits") or {}
        up: list[str] = []
        down: list[str] = []
        _cmp_amount_list(la.get("spend"), lb.get("spend"), "spend limit", up, down)
        ra = [{"currency": "calls", "per": r["per"], "amount": r["count"]} for r in la.get("rate", [])]
        rb = [{"currency": "calls", "per": r["per"], "amount": r["count"]} for r in lb.get("rate", [])]
        _cmp_amount_list(ra, rb, "rate limit", up, down)
        _cmp_ceiling(la.get("records_per_call"), lb.get("records_per_call"), "records_per_call", up, down)
        if up:
            ctx.add("tool.limits.escalated", fcs, "; ".join(up))
        if down:
            ctx.add("tool.limits.reduced", fcs, "; ".join(down))

    fcs = ctx.under("privileges.approval")
    if fcs:
        weak: list[str] = []
        strong: list[str] = []
        other: list[str] = []
        _cmp_approval(ctx.get("a", "privileges.approval"), ctx.get("b", "privileges.approval"), "approval", weak, strong, other)
        for name, items in (("weakened", weak), ("strengthened", strong), ("modified", other)):
            if items:
                ctx.add(f"tool.approval.{name}", fcs, "; ".join(items))


def _an_tool_provider(ctx: _Ctx) -> None:
    ctx.simple("tool_provider.identity_changed", "kind", "name")
    ctx.simple("tool_provider.version_changed", "version", "package")
    ctx.simple("tool_provider.endpoint_changed", "endpoint", "transport")


def _an_data_source(ctx: _Ctx) -> None:
    ctx.simple("data_source.identity_changed", "name", "kind", "owner", "location")
    ctx.simple("data_source.snapshot_changed", "snapshot")
    _cmp_classification(ctx, "classification", "data_source.classification")
    _cmp_set(ctx, "access_scope", "data_source.access_scope.escalated", "data_source.access_scope.reduced")


def _an_retrieval(ctx: _Ctx) -> None:
    _cmp_set(ctx, "sources", "retrieval.sources_added", "retrieval.sources_removed")
    ctx.simple("retrieval.model_ref_changed", "embedding_model_ref", "reranker_model_ref")
    ctx.simple("retrieval.index_changed", "index")
    ctx.simple("retrieval.parameters_changed", "chunking", "parameters")


def _an_static_context(ctx: _Ctx) -> None:
    ctx.simple("static_context.content_changed", "content")
    ctx.simple("static_context.placement_changed", "name", "injection", "applies_to")


def _an_memory(ctx: _Ctx) -> None:
    for key, order in (("mode", MEMORY_MODE), ("scope", MEMORY_SCOPE)):
        fcs = ctx.under(key)
        if fcs:
            a, b = ctx.get("a", key), ctx.get("b", key)
            name = "escalated" if _rank(order, b) > _rank(order, a) else "reduced"
            ctx.add(f"memory.{key}.{name}", fcs, f"{key} {a} -> {b}")
    fcs = ctx.under("retention")
    if fcs:
        ra, rb = ctx.get("a", "retention") or {}, ctx.get("b", "retention") or {}
        up: list[str] = []
        down: list[str] = []
        for k in ("max_age_days", "max_items"):
            _cmp_ceiling(ra.get(k), rb.get(k), k, up, down)
        if up:
            ctx.add("memory.retention.escalated", fcs, "; ".join(up))
        if down:
            ctx.add("memory.retention.reduced", fcs, "; ".join(down))
    _cmp_set(ctx, "writes", "memory.writes.escalated", "memory.writes.reduced")
    _cmp_classification(ctx, "classification", "memory.classification")


def _an_guardrail(ctx: _Ctx) -> None:
    weak: list[str] = []
    strong: list[str] = []
    claimed: list[FieldChange] = []
    fcs = ctx.under("enforcement")
    if fcs:
        a, b = ctx.get("a", "enforcement"), ctx.get("b", "enforcement")
        (strong if _rank(ENFORCEMENT, b) > _rank(ENFORCEMENT, a) else weak).append(f"enforcement {a} -> {b}")
        claimed += fcs
    for key in ("positions", "applies_to"):
        fcs = ctx.under(key)
        if fcs:
            a, b = set(ctx.get("a", key) or []), set(ctx.get("b", key) or [])
            if a - b:
                weak.append(f"{key} -" + ",".join(sorted(a - b)))
            if b - a:
                strong.append(f"{key} +" + ",".join(sorted(b - a)))
            claimed += fcs
    if weak:
        ctx.add("guardrail.weakened", claimed, "; ".join(weak))
    if strong:
        ctx.add("guardrail.strengthened", claimed, "; ".join(strong))
    ctx.simple("guardrail.modified", "kind", "classifier_model_ref", "policy", "threshold")


def _an_orchestration(ctx: _Ctx) -> None:
    ctx.simple("orchestration.pattern_changed", "pattern")
    ctx.simple("orchestration.logic_changed", "logic")
    fcs = ctx.under("limits")
    if fcs:
        la, lb = ctx.get("a", "limits") or {}, ctx.get("b", "limits") or {}
        up: list[str] = []
        down: list[str] = []
        for k in ("max_iterations", "max_tool_calls", "timeout_seconds"):
            _cmp_ceiling(la.get(k), lb.get(k), k, up, down)
        _cmp_ceiling((la.get("retry") or {}).get("max_attempts"), (lb.get("retry") or {}).get("max_attempts"), "retry.max_attempts", up, down)
        if up:
            ctx.add("orchestration.limits.escalated", fcs, "; ".join(up))
        if down:
            ctx.add("orchestration.limits.reduced", fcs, "; ".join(down))
        if not up and not down:
            ctx.add("orchestration.limits.modified", fcs, _describe(fcs))


def _an_autonomy(ctx: _Ctx) -> None:
    weak: list[str] = []
    strong: list[str] = []
    other: list[str] = []
    _cmp_amount_list(ctx.get("a", "spend_ceilings"), ctx.get("b", "spend_ceilings"), "spend ceiling", weak, strong)
    for key, add_is_weak in (("allowed_actions", True), ("denied_actions", False)):
        a, b = set(ctx.get("a", key) or []), set(ctx.get("b", key) or [])
        if b - a:
            (weak if add_is_weak else strong).append(f"{key} +" + ",".join(sorted(b - a)))
        if a - b:
            (strong if add_is_weak else weak).append(f"{key} -" + ",".join(sorted(a - b)))
    ca = {c["action"]: c for c in ctx.get("a", "approval_checkpoints") or []}
    cb = {c["action"]: c for c in ctx.get("b", "approval_checkpoints") or []}
    for act in sorted(set(ca) | set(cb)):
        if act not in cb:
            weak.append(f"approval checkpoint '{act}' removed")
        elif act not in ca:
            strong.append(f"approval checkpoint '{act}' added")
        elif ca[act] != cb[act]:
            _cmp_approval(ca[act], cb[act], f"checkpoint '{act}'", weak, strong, other)
    ea = {r["id"]: r for r in ctx.get("a", "escalation_rules") or []}
    eb = {r["id"]: r for r in ctx.get("b", "escalation_rules") or []}
    for rid in sorted(set(ea) | set(eb)):
        if rid not in eb:
            weak.append(f"escalation rule '{rid}' removed")
        elif rid not in ea:
            strong.append(f"escalation rule '{rid}' added")
        elif ea[rid] != eb[rid]:
            other.append(f"escalation rule '{rid}' changed")
    _cmp_ceiling(ctx.get("a", "max_autonomous_steps"), ctx.get("b", "max_autonomous_steps"), "max_autonomous_steps", weak, strong)
    fcs = ctx.under("spend_ceilings", "allowed_actions", "denied_actions", "approval_checkpoints", "escalation_rules", "max_autonomous_steps")
    for name, items in (("weakened", weak), ("strengthened", strong), ("modified", other)):
        if items:
            ctx.add(f"autonomy_policy.{name}", fcs, "; ".join(items))


def _an_sub_agent(ctx: _Ctx) -> None:
    ctx.simple("sub_agent.role_changed", "role")
    ctx.simple("sub_agent.invocation_changed", "invocation")
    # root_hash / back_reference are handled by the caller (recursion or opaque).


def _an_runtime(ctx: _Ctx) -> None:
    ctx.simple("runtime.region_changed", "region")
    ctx.simple("runtime.changed", "image", "framework", "language")


ANALYZERS: dict[str, Callable[[_Ctx], None]] = {
    "model": _an_model,
    "prompt": _an_prompt,
    "tool": _an_tool,
    "tool_provider": _an_tool_provider,
    "data_source": _an_data_source,
    "retrieval": _an_retrieval,
    "static_context": _an_static_context,
    "memory": _an_memory,
    "guardrail": _an_guardrail,
    "orchestration": _an_orchestration,
    "autonomy_policy": _an_autonomy,
    "sub_agent": _an_sub_agent,
    "runtime": _an_runtime,
}


# ----------------------------------------------------------------- top level


def _ceilings(m: Manifest) -> tuple[int, int, set[str]]:
    se, lvl, cats = 0, 0, set()
    for c in m.components:
        spec = c.get("spec")
        if spec is None:
            continue
        if c["type"] == "tool":
            p = spec.get("privileges", {})
            se = max(se, _rank(SIDE_EFFECT, p.get("side_effect")))
            da = p.get("data_access", {})
        elif c["type"] == "data_source":
            da = spec.get("classification", {})
        else:
            continue
        lvl = max(lvl, _rank(CLASSIFICATION, da.get("level")))
        cats |= set(da.get("categories", []))
    return se, lvl, cats


def _diff_component(path: str, ca: dict, cb: dict, ha: str, hb: str, ma: Manifest, mb: Manifest, out: list[ComponentChange]) -> None:
    ctype, cid = ca["type"], ca["id"]
    change = ComponentChange(path, ctype, cid, "modified", before_hash=ha, after_hash=hb)
    if "spec" not in ca or "spec" not in cb:
        change.opaque = True
        change.facets.append(Facet(f"{ctype}.opaque_change", [], "component content not disclosed on at least one side"))
        out.append(change)
        return
    body_a = canonical.leaf_body(ca)
    body_b = canonical.leaf_body(cb)
    change.fields = diff_values(body_a.get("spec", {}), body_b.get("spec", {}), "spec") + diff_values(
        body_a.get("extensions", {}), body_b.get("extensions", {}), "extensions"
    )
    ctx = _Ctx(body_a["spec"], body_b["spec"], ca.get("spec", {}), cb.get("spec", {}), change.fields)
    analyzer = ANALYZERS.get(ctype)
    if analyzer:
        analyzer(ctx)
    claimed = {f for facet in ctx.facets for f in facet.fields}
    nested_handled = False
    if ctype == "sub_agent":
        link = [f for f in change.fields if f.field in ("spec.root_hash", "spec.back_reference")]
        sa, sb = ma.embedded(ca), mb.embedded(cb)
        if link and sa is not None and sb is not None:
            _diff_manifests(sa, sb, path + "/", out)
            claimed |= {f.field for f in link}
            nested_handled = True
        elif link:
            change.opaque = True
            ctx.add("sub_agent.opaque_change", link, "sub-agent root hash changed; its manifest is not embedded on both sides")
    ext = [f for f in change.fields if f.field.startswith("extensions") and f.field not in claimed]
    if ext:
        ctx.add(f"{ctype}.extension_changed", ext, _describe(ext))
    rest = [f for f in change.fields if f.field not in claimed and not f.field.startswith("extensions")]
    if rest:
        ctx.add(f"{ctype}.other_changed" if analyzer else f"{ctype}.changed", rest, _describe(rest))
    change.facets = sorted(ctx.facets, key=lambda f: f.name)
    if change.facets or not nested_handled:
        out.append(change)


def _diff_manifests(ma: Manifest, mb: Manifest, prefix: str, out: list[ComponentChange]) -> None:
    la, lb = ma.leaves(), mb.leaves()
    if ma.metadata != mb.metadata:
        fcs = diff_values(ma.metadata, mb.metadata, "metadata")
        out.append(
            ComponentChange(
                prefix + "metadata", "metadata", "metadata", "modified", fields=fcs,
                facets=[Facet("metadata.changed", sorted(f.field for f in fcs), _describe(fcs))],
            )
        )
    for key in sorted(set(la) | set(lb)):
        ctype, cid = key
        path = f"{prefix}{ctype}:{cid}"
        if key not in lb:
            out.append(ComponentChange(path, ctype, cid, "removed", before_hash=la[key], facets=[Facet(f"{ctype}.removed")]))
        elif key not in la:
            out.append(ComponentChange(path, ctype, cid, "added", after_hash=lb[key], facets=[Facet(f"{ctype}.added")]))
        elif la[key] != lb[key]:
            _diff_component(path, ma.component(*key), mb.component(*key), la[key], lb[key], ma, mb, out)
    # Agent-level capability envelope (SPEC.md §6.4)
    sa, da, ka = _ceilings(ma)
    sb, db, kb = _ceilings(mb)
    agent_facets = []
    if sb > sa:
        agent_facets.append(Facet("agent.side_effect_ceiling.escalated", [], f"max tool side_effect {SIDE_EFFECT[sa]} -> {SIDE_EFFECT[sb]}"))
    if db > da or kb - ka:
        bits = []
        if db > da:
            bits.append(f"max data level {CLASSIFICATION[da]} -> {CLASSIFICATION[db]}")
        if kb - ka:
            bits.append("new data categories +" + ",".join(sorted(kb - ka)))
        agent_facets.append(Facet("agent.data_ceiling.escalated", [], "; ".join(bits)))
    if agent_facets:
        out.append(ComponentChange(prefix + "agent", "agent", "agent", "modified", facets=agent_facets))


def diff(a: Manifest | dict[str, Any], b: Manifest | dict[str, Any]) -> ManifestDiff:
    """Compare two manifests component by component."""
    ma, mb = _as_manifest(a), _as_manifest(b)
    out: list[ComponentChange] = []
    _diff_manifests(ma, mb, "", out)
    return ManifestDiff(ma.root_hash(), mb.root_hash(), out)
