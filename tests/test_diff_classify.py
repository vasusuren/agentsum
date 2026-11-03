"""Diff correctness and default-policy classification, per component type and rule."""

import copy
import json

import pytest

import agent_manifest as am

from conftest import ROOT, comp

S = "spec"


def spec(doc, t, i):
    return comp(doc, t, i)["spec"]


def priv(doc, i="issue-refund"):
    return spec(doc, "tool", i)["privileges"]


def sub(doc):
    return comp(doc, "sub_agent", "helper")["manifest"]


# (case id, mutation, expected {(path, facet)}, expected tier, expected rule ids)
CASES = [
    # metadata / runtime
    ("metadata", lambda d: d["metadata"].update(name="x"), {("metadata", "metadata.changed")}, 0, {"metadata-only"}),
    ("runtime-framework", lambda d: spec(d, "runtime", "deployment")["framework"].update(version="3.3.0"), {("runtime:deployment", "runtime.changed")}, 0, {"runtime-change"}),
    ("runtime-region", lambda d: spec(d, "runtime", "deployment").update(region="us-east"), {("runtime:deployment", "runtime.region_changed")}, 1, {"runtime-region"}),
    # models
    ("model-snapshot", lambda d: spec(d, "model", "primary").update(snapshot="2026-10-01"), {("model:primary", "model.version_bump")}, 1, {"model-version-bump"}),
    ("model-same-family", lambda d: spec(d, "model", "primary").update(model_id="general-chat-xl"), {("model:primary", "model.version_bump")}, 1, {"model-version-bump"}),
    ("model-other-family", lambda d: spec(d, "model", "primary").update(model_id="other", family="other"), {("model:primary", "model.model_changed")}, 2, {"model-swap"}),
    ("model-provider", lambda d: spec(d, "model", "primary").update(provider="another"), {("model:primary", "model.provider_changed")}, 2, {"model-swap"}),
    ("model-params", lambda d: spec(d, "model", "primary")["parameters"].update(temperature=0.9), {("model:primary", "model.parameters_changed")}, 1, {"model-parameters"}),
    ("model-endpoint", lambda d: spec(d, "model", "primary")["endpoint"].update(region="us"), {("model:primary", "model.endpoint_changed")}, 1, {"model-parameters"}),
    ("model-role", lambda d: spec(d, "model", "primary").update(role="judge"), {("model:primary", "model.role_changed")}, 2, {"model-other"}),
    ("model-fingerprint", lambda d: spec(d, "model", "primary").update(behavioral_fingerprint={"probe_set": "p1", "results": {"content_hash": "sha256:" + "c" * 64}}), {("model:primary", "model.behavior_fingerprint_changed")}, 2, {"model-other"}),
    ("model-added", lambda d: d["components"].append({"type": "model", "id": "judge", S: {"provider": "p", "model_id": "j", "role": "judge"}}), {("model:judge", "model.added")}, 2, {"model-other"}),
    # prompts
    ("prompt-edit", lambda d: spec(d, "prompt", "system")["template"].update(inline_text="Be terse."), {("prompt:system", "prompt.template_changed")}, 1, {"prompt-edit"}),
    ("prompt-whitespace", lambda d: spec(d, "prompt", "system")["template"].update(inline_text=spec(d, "prompt", "system")["template"]["inline_text"].replace(". ", ".  ")), {("prompt:system", "prompt.template_whitespace_changed")}, 1, {"prompt-edit"}),
    ("prompt-variables", lambda d: spec(d, "prompt", "system").update(variables=["customer_name"]), {("prompt:system", "prompt.template_changed")}, 1, {"prompt-edit"}),
    ("prompt-kind", lambda d: spec(d, "prompt", "system").update(kind="developer"), {("prompt:system", "prompt.kind_changed")}, 2, {"prompt-kind"}),
    # tools: implementation & interface
    ("tool-impl-bump", lambda d: spec(d, "tool", "issue-refund").update(version="1.4.3"), {("tool:issue-refund", "tool.implementation_changed")}, 1, {"tool-implementation"}),
    ("tool-description", lambda d: spec(d, "tool", "issue-refund")["interface"]["description"].update(inline_text="Refund an order."), {("tool:issue-refund", "tool.description_changed")}, 1, {"tool-implementation"}),
    ("tool-schema", lambda d: spec(d, "tool", "issue-refund")["interface"]["input_schema"]["inline_json"]["properties"].update(note={"type": "string"}), {("tool:issue-refund", "tool.interface_changed")}, 2, {"tool-new-or-interface"}),
    ("tool-endpoint", lambda d: spec(d, "tool", "issue-refund").update(endpoint="https://other.example.com"), {("tool:issue-refund", "tool.endpoint_changed")}, 2, {"tool-new-or-interface"}),
    ("tool-added-read", lambda d: d["components"].append({"type": "tool", "id": "faq", S: {"name": "faq", "source": "builtin", "interface": {}, "privileges": {"side_effect": "none", "data_access": {"level": "public"}, "approval": {"mode": "none"}}}}), {("tool:faq", "tool.added")}, 2, {"tool-new-or-interface"}),
    ("tool-removed", lambda d: d["components"].remove(comp(d, "tool", "crm-note")), {("tool:crm-note", "tool.removed")}, 1, {"tool-implementation"}),
    # tools: privileges
    ("side-effect-up", lambda d: priv(d, "ticket-lookup").update(side_effect="write_external"), {("tool:ticket-lookup", "tool.side_effect.escalated")}, 3, {"tool-privilege-escalation"}),
    ("side-effect-down", lambda d: priv(d, "crm-note").update(side_effect="read"), {("tool:crm-note", "tool.side_effect.reduced")}, 1, {"tool-implementation"}),
    ("data-level-up", lambda d: priv(d, "crm-note")["data_access"].update(level="confidential"), {("tool:crm-note", "tool.data_access.escalated")}, 3, {"tool-privilege-escalation"}),
    ("data-category-added", lambda d: priv(d, "ticket-lookup")["data_access"]["categories"].append("health"), {("tool:ticket-lookup", "tool.data_access.escalated"), ("agent", "agent.data_ceiling.escalated")}, 3, {"tool-privilege-escalation", "agent-ceiling"}),
    ("data-category-removed", lambda d: priv(d, "ticket-lookup")["data_access"].update(categories=[]), {("tool:ticket-lookup", "tool.data_access.reduced")}, 1, {"tool-implementation"}),
    ("scope-added", lambda d: priv(d, "ticket-lookup")["auth_scopes"].append("tickets:write"), {("tool:ticket-lookup", "tool.auth_scope.escalated")}, 3, {"tool-privilege-escalation"}),
    ("scope-removed", lambda d: priv(d).update(auth_scopes=[]), {("tool:issue-refund", "tool.auth_scope.reduced")}, 1, {"tool-implementation"}),
    ("principal", lambda d: priv(d).update(principal="end_user_delegated"), {("tool:issue-refund", "tool.principal_changed")}, 3, {"tool-privilege-escalation"}),
    ("spend-up", lambda d: priv(d)["limits"]["spend"][1].update(amount=9000), {("tool:issue-refund", "tool.limits.escalated")}, 3, {"tool-privilege-escalation"}),
    ("spend-removed", lambda d: priv(d)["limits"].update(spend=[priv(d)["limits"]["spend"][0]]), {("tool:issue-refund", "tool.limits.escalated")}, 3, {"tool-privilege-escalation"}),
    ("spend-down", lambda d: priv(d)["limits"]["spend"][0].update(amount=50), {("tool:issue-refund", "tool.limits.reduced")}, 1, {"tool-implementation"}),
    ("rate-up", lambda d: priv(d, "ticket-lookup")["limits"]["rate"][0].update(count=600), {("tool:ticket-lookup", "tool.limits.escalated")}, 3, {"tool-privilege-escalation"}),
    ("records-removed", lambda d: priv(d, "ticket-lookup")["limits"].pop("records_per_call"), {("tool:ticket-lookup", "tool.limits.escalated")}, 3, {"tool-privilege-escalation"}),
    ("approval-removed", lambda d: priv(d).update(approval={"mode": "none"}), {("tool:issue-refund", "tool.approval.weakened")}, 3, {"tool-approval-weakened"}),
    ("approval-threshold-up", lambda d: priv(d)["approval"]["threshold"].update(amount=250), {("tool:issue-refund", "tool.approval.weakened")}, 3, {"tool-approval-weakened"}),
    ("approval-currency", lambda d: priv(d)["approval"]["threshold"].update(currency="USD"), {("tool:issue-refund", "tool.approval.modified")}, 3, {"tool-approval-weakened"}),
    ("approval-two-person", lambda d: priv(d).update(approval={"mode": "two_person"}), {("tool:issue-refund", "tool.approval.strengthened")}, 1, {"tool-implementation"}),
    ("approval-always", lambda d: priv(d)["approval"].pop("threshold"), {("tool:issue-refund", "tool.approval.strengthened")}, 1, {"tool-implementation"}),
    ("agent-side-effect-ceiling", lambda d: d["components"].append({"type": "tool", "id": "delete-account", S: {"name": "delete_account", "source": "http_api", "interface": {}, "privileges": {"side_effect": "irreversible", "data_access": {"level": "confidential"}, "approval": {"mode": "two_person"}}}}), {("tool:delete-account", "tool.added"), ("agent", "agent.side_effect_ceiling.escalated")}, 3, {"tool-new-or-interface", "agent-ceiling"}),
    # tool providers
    ("provider-version", lambda d: spec(d, "tool_provider", "crm-mcp").update(version="1.1.0"), {("tool_provider:crm-mcp", "tool_provider.version_changed")}, 1, {"tool-provider-version"}),
    ("provider-endpoint", lambda d: spec(d, "tool_provider", "crm-mcp").update(transport="streamable_http"), {("tool_provider:crm-mcp", "tool_provider.endpoint_changed")}, 2, {"tool-provider-material"}),
    ("provider-added", lambda d: d["components"].append({"type": "tool_provider", "id": "x", S: {"kind": "mcp_server", "name": "x"}}), {("tool_provider:x", "tool_provider.added")}, 2, {"tool-provider-material"}),
    # data & retrieval
    ("corpus-refresh", lambda d: spec(d, "data_source", "help-center").update(snapshot={"declared_ref": "export-2026-10-31"}), {("data_source:help-center", "data_source.snapshot_changed")}, 1, {"corpus-refresh"}),
    ("data-source-owner", lambda d: spec(d, "data_source", "help-center").update(owner="someone-else"), {("data_source:help-center", "data_source.identity_changed")}, 2, {"data-source-new"}),
    ("data-source-class-up", lambda d: spec(d, "data_source", "help-center")["classification"].update(level="internal"), {("data_source:help-center", "data_source.classification.escalated")}, 3, {"data-source-escalation"}),
    ("data-source-scope-up", lambda d: spec(d, "data_source", "help-center").update(access_scope=["drafts"]), {("data_source:help-center", "data_source.access_scope.escalated")}, 3, {"data-source-escalation"}),
    ("data-source-added", lambda d: d["components"].append({"type": "data_source", "id": "orders", S: {"name": "Orders", "kind": "database", "classification": {"level": "public"}}}), {("data_source:orders", "data_source.added")}, 2, {"data-source-new"}),
    ("retrieval-topk", lambda d: spec(d, "retrieval", "kb")["parameters"].update(top_k=10), {("retrieval:kb", "retrieval.parameters_changed")}, 1, {"retrieval-tweak"}),
    ("retrieval-chunking", lambda d: spec(d, "retrieval", "kb")["chunking"].update(size=1000), {("retrieval:kb", "retrieval.parameters_changed")}, 1, {"retrieval-tweak"}),
    ("retrieval-index", lambda d: spec(d, "retrieval", "kb")["index"].update(version={"declared_ref": "kb-index-2026-10-31"}), {("retrieval:kb", "retrieval.index_changed")}, 1, {"retrieval-tweak"}),
    ("retrieval-embedder", lambda d: spec(d, "retrieval", "kb").update(embedding_model_ref="primary"), {("retrieval:kb", "retrieval.model_ref_changed")}, 2, {"retrieval-material"}),
    ("static-context", lambda d: spec(d, "static_context", "refund-policy")["content"].update(inline_text="Refunds within 14 days."), {("static_context:refund-policy", "static_context.content_changed")}, 1, {"static-context"}),
    # memory
    ("memory-persistent", lambda d: spec(d, "memory", "conversation").update(mode="persistent"), {("memory:conversation", "memory.mode.escalated")}, 2, {"memory-material"}),
    ("memory-scope", lambda d: spec(d, "memory", "conversation").update(scope="tenant"), {("memory:conversation", "memory.scope.escalated")}, 3, {"memory-scope"}),
    ("memory-writes-removed", lambda d: spec(d, "memory", "conversation").update(writes=[]), {("memory:conversation", "memory.writes.reduced")}, 1, {"memory-reduced"}),
    ("memory-retention", lambda d: spec(d, "memory", "conversation").update(retention={"max_age_days": 30}), {("memory:conversation", "memory.retention.reduced")}, 1, {"memory-reduced"}),
    # guardrails
    ("guardrail-removed", lambda d: d["components"].remove(comp(d, "guardrail", "pii-output")), {("guardrail:pii-output", "guardrail.removed")}, 2, {"guardrail-weakened"}),
    ("guardrail-monitor", lambda d: spec(d, "guardrail", "pii-output").update(enforcement="monitor"), {("guardrail:pii-output", "guardrail.weakened")}, 2, {"guardrail-weakened"}),
    ("guardrail-block", lambda d: spec(d, "guardrail", "pii-output").update(enforcement="block"), {("guardrail:pii-output", "guardrail.strengthened")}, 1, {"guardrail-strengthened"}),
    ("guardrail-position", lambda d: spec(d, "guardrail", "pii-output").update(positions=["post_model", "post_tool"]), {("guardrail:pii-output", "guardrail.strengthened")}, 1, {"guardrail-strengthened"}),
    ("guardrail-policy", lambda d: spec(d, "guardrail", "pii-output")["policy"].update(inline_text="Redact card numbers."), {("guardrail:pii-output", "guardrail.modified")}, 2, {"guardrail-weakened"}),
    # orchestration
    ("orchestration-commit", lambda d: spec(d, "orchestration", "main").update(logic={"declared_ref": "git+https://git.example.com/support/agent@0000000000000000000000000000000000000001"}), {("orchestration:main", "orchestration.logic_changed")}, 1, {"orchestration-logic"}),
    ("orchestration-limits", lambda d: spec(d, "orchestration", "main")["limits"].update(max_iterations=20), {("orchestration:main", "orchestration.limits.escalated")}, 1, {"orchestration-logic"}),
    ("orchestration-pattern", lambda d: spec(d, "orchestration", "main").update(pattern="graph"), {("orchestration:main", "orchestration.pattern_changed")}, 2, {"orchestration-pattern"}),
    # autonomy
    ("autonomy-ceiling-up", lambda d: spec(d, "autonomy_policy", "default")["spend_ceilings"][0].update(amount=50000), {("autonomy_policy:default", "autonomy_policy.weakened")}, 3, {"autonomy-loosened"}),
    ("autonomy-deny-removed", lambda d: spec(d, "autonomy_policy", "default").update(denied_actions=["close_account"]), {("autonomy_policy:default", "autonomy_policy.weakened")}, 3, {"autonomy-loosened"}),
    ("autonomy-allow-added", lambda d: spec(d, "autonomy_policy", "default").update(allowed_actions=["send_voucher"]), {("autonomy_policy:default", "autonomy_policy.weakened")}, 3, {"autonomy-loosened"}),
    ("autonomy-deny-added", lambda d: spec(d, "autonomy_policy", "default")["denied_actions"].append("export_data"), {("autonomy_policy:default", "autonomy_policy.strengthened")}, 1, {"autonomy-tightened"}),
    ("autonomy-rule-changed", lambda d: spec(d, "autonomy_policy", "default")["escalation_rules"][0].update(condition="customer asks for a human"), {("autonomy_policy:default", "autonomy_policy.modified")}, 3, {"autonomy-loosened"}),
    ("autonomy-removed", lambda d: d["components"].remove(comp(d, "autonomy_policy", "default")), {("autonomy_policy:default", "autonomy_policy.removed")}, 3, {"autonomy-loosened"}),
    # sub-agents (embedded: change reported inside the sub-tree)
    ("sub-agent-nested-model", lambda d: sub(d)["components"][0]["spec"].update(provider="elsewhere"), {("sub_agent:helper/model:m", "model.provider_changed")}, 2, {"model-swap"}),
    ("sub-agent-nested-prompt", lambda d: sub(d)["components"][1]["spec"]["template"].update(inline_text="Help, briefly."), {("sub_agent:helper/prompt:system", "prompt.template_changed")}, 1, {"prompt-edit"}),
    ("sub-agent-role", lambda d: comp(d, "sub_agent", "helper")["spec"].update(role="critic"), {("sub_agent:helper", "sub_agent.role_changed")}, 2, {"sub-agent-material"}),
    ("sub-agent-removed", lambda d: d["components"].remove(comp(d, "sub_agent", "helper")), {("sub_agent:helper", "sub_agent.removed")}, 2, {"sub-agent-material"}),
    # extension / unknown
    ("extension", lambda d: comp(d, "tool", "issue-refund").update(extensions={"example.org/risk": {"rating": "high"}}), {("tool:issue-refund", "tool.extension_changed")}, 2, {"default"}),
    ("extension-type", lambda d: d["components"].append({"type": "x-example.org.ledger", "id": "l", S: {"anything": 1}}), {("x-example.org.ledger:l", "x-example.org.ledger.added")}, 2, {"default"}),
]


def run(full, mutate):
    b = copy.deepcopy(full)
    mutate(b)
    b = am.fill_root_hashes(b)
    am.validate(b)
    d = am.diff(full, b)
    return d, am.classify(d)


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_case(full, case):
    _, mutate, facets, tier, rules = case
    d, result = run(full, mutate)
    got = {(c.path, f.name) for c in d.changes for f in c.facets}
    assert got == facets
    assert result.tier == tier
    assert {r.rule for r in result.reasons} == rules
    for r in result.reasons:
        assert r.path and r.facet and r.rule_description


def test_every_default_rule_exercised():
    policy = am.load_policy()
    exercised = set().union(*(c[4] for c in CASES))
    # rules for opaque changes are covered in test_private_diffs below
    opaque_only = {r["id"] for r in policy["rules"] if all(f.endswith("opaque_change") for f in r["match"]["facets"])}
    missing = {r["id"] for r in policy["rules"]} - exercised - opaque_only
    assert not missing, f"default-policy rules without a test case: {sorted(missing)}"


def test_every_core_type_exercised():
    types = {p.split("/")[-1].split(":")[0] for c in CASES for p, _ in c[2]}
    assert set(am.manifest.CORE_TYPES) <= types | {"agent"}


def test_no_change(full):
    d = am.diff(full, copy.deepcopy(full))
    assert d.identical and d.changes == []
    r = am.classify(d)
    assert r.tier == 0 and r.reasons == []


def test_highest_tier_wins(full):
    b = copy.deepcopy(full)
    spec(b, "prompt", "system")["template"]["inline_text"] = "x"
    priv(b)["side_effect"] = "irreversible"
    r = am.classify(am.diff(full, b))
    assert r.tier == 3 and [x.tier for x in r.reasons] == [3, 3, 1]  # tool + agent ceiling, prompt


def test_field_level_report(full):
    b = copy.deepcopy(full)
    priv(b)["limits"]["spend"][0]["amount"] = 2000
    priv(b)["auth_scopes"] = ["refunds:create", "refunds:void"]
    (change,) = am.diff(full, b).changes
    fields = {f.field: f for f in change.fields}
    assert fields["spec.privileges.auth_scopes"].added_items == ["refunds:void"]
    assert fields["spec.privileges.limits.spend"].before[0]["amount"] == 500
    assert "spend limit EUR/transaction 500 -> 2000" in next(f.detail for f in change.facets if f.name == "tool.limits.escalated")


def test_diff_never_contains_inline_content(full):
    b = copy.deepcopy(full)
    spec(b, "prompt", "system")["template"]["inline_text"] = "SECRET NEW PROMPT"
    out = json.dumps(am.diff(full, b).to_dict())
    assert "SECRET" not in out and "customer support assistant" not in out


# ------------------------------------------------------------ private diffs


@pytest.mark.parametrize(
    "selector,mutate,facet,tier",
    [
        ("tool:issue-refund", lambda d: priv(d).update(side_effect="irreversible"), "tool.opaque_change", 3),
        ("prompt:system", lambda d: spec(d, "prompt", "system")["template"].update(inline_text="x"), "prompt.opaque_change", 1),
        ("model:primary", lambda d: spec(d, "model", "primary").update(snapshot="new"), "model.opaque_change", 2),
        ("autonomy_policy:default", lambda d: spec(d, "autonomy_policy", "default").update(max_autonomous_steps=5), "autonomy_policy.opaque_change", 3),
        ("memory:conversation", lambda d: spec(d, "memory", "conversation").update(mode="none"), "memory.opaque_change", 3),
        ("guardrail:pii-output", lambda d: spec(d, "guardrail", "pii-output").update(enforcement="block"), "guardrail.opaque_change", 2),
        ("data_source:help-center", lambda d: spec(d, "data_source", "help-center").update(owner="z"), "data_source.opaque_change", 3),
        ("retrieval:kb", lambda d: spec(d, "retrieval", "kb")["parameters"].update(top_k=3), "retrieval.opaque_change", 2),
        ("static_context:refund-policy", lambda d: spec(d, "static_context", "refund-policy")["content"].update(inline_text="y"), "static_context.opaque_change", 1),
        ("orchestration:main", lambda d: spec(d, "orchestration", "main").update(pattern="graph"), "orchestration.opaque_change", 2),
        ("tool_provider:crm-mcp", lambda d: spec(d, "tool_provider", "crm-mcp").update(version="9"), "tool_provider.opaque_change", 2),
        ("runtime:deployment", lambda d: spec(d, "runtime", "deployment").update(region="ap"), "runtime.opaque_change", 1),
    ],
)
def test_private_diffs(full, selector, mutate, facet, tier):
    b = copy.deepcopy(full)
    mutate(b)
    pa = am.redact(full, components=[selector])
    pb = am.redact(b, components=[selector])
    d = am.diff(pa, pb)
    (change,) = [c for c in d.changes if c.path == selector]
    assert change.opaque and [f.name for f in change.facets] == [facet]
    assert am.classify(d).tier == tier


def test_sub_agent_without_embedded_manifest_is_opaque(full):
    b = copy.deepcopy(full)
    sub(b)["components"][1]["spec"]["template"]["inline_text"] = "changed"
    b = am.fill_root_hashes(b)
    d = am.diff(am.redact(full, drop_embedded=True), am.redact(b, drop_embedded=True))
    (change,) = d.changes
    assert change.opaque and change.facets[0].name == "sub_agent.opaque_change"
    assert am.classify(d).tier == 3


def test_content_redacted_still_detects_field_changes(full):
    b = copy.deepcopy(full)
    spec(b, "prompt", "system")["template"]["inline_text"] = "new"
    d = am.diff(am.redact(full), am.redact(b))
    (change,) = d.changes
    assert not change.opaque and change.facets[0].name == "prompt.template_changed"


# ------------------------------------------------------------ custom policies


def test_custom_policy_path_rule_and_default(full):
    strict = json.loads((ROOT / "policies" / "strict-example.json").read_text())
    b = copy.deepcopy(full)
    priv(b)["approval"]["threshold"]["amount"] = 50  # strengthened: tier 1 by default
    spec(b, "prompt", "system")["template"]["inline_text"] = "x"
    default = am.classify(am.diff(full, b))
    custom = am.classify(am.diff(full, b), strict)
    assert default.tier == 1
    assert custom.tier == 3
    assert any(r.rule == "payments-tools-always-tier3" for r in custom.reasons)


def test_unmatched_facet_uses_default_tier(full):
    policy = {"policy_version": "0.1", "id": "empty", "tiers": [{"level": 0, "name": "zero"}, {"level": 5, "name": "five"}], "default_tier": 5, "rules": []}
    b = copy.deepcopy(full)
    b["metadata"]["name"] = "renamed"
    r = am.classify(am.diff(full, b), policy)
    assert r.tier == 5 and r.reasons[0].rule == "default" and r.tier_name == "five"
