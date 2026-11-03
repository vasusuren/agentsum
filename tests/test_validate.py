import copy

import pytest

import agent_manifest as am

from conftest import comp


def errors(doc):
    return am.validation_errors(doc)


def test_full_fixture_valid(full):
    am.validate(full)


def test_unknown_reference(full):
    comp(full, "retrieval", "kb")["spec"]["embedding_model_ref"] = "missing"
    assert any("unknown model:missing" in e for e in errors(full))


def test_duplicate_component(full):
    full["components"].append(copy.deepcopy(comp(full, "prompt", "system")))
    assert any("duplicate component prompt:system" in e for e in errors(full))


def test_sub_agent_root_mismatch(full):
    comp(full, "sub_agent", "helper")["spec"]["root_hash"] = "sha256:" + "2" * 64
    assert any("does not match" in e for e in errors(full))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: comp(d, "tool", "issue-refund")["spec"]["privileges"].pop("side_effect"),
        lambda d: comp(d, "tool", "issue-refund")["spec"]["privileges"].update(side_effect="maybe"),
        lambda d: comp(d, "prompt", "system")["spec"]["template"].update(declared_ref="x"),
        lambda d: comp(d, "model", "primary").update(id="Has Spaces"),
        lambda d: comp(d, "model", "primary")["spec"].update(temprature=1),
        lambda d: d.update(spec_version="1.0"),
        lambda d: comp(d, "prompt", "system").update(manifest={"spec_version": "0.1", "components": []}),
        lambda d: d["components"].append({"type": "tool", "id": "no-spec"}),
    ],
)
def test_schema_rejections(full, mutate):
    mutate(full)
    assert errors(full)


def test_extension_type_and_hash_only_components_allowed(full):
    full["components"].append({"type": "x-example.org.ledger", "id": "l", "spec": {"anything": [1, 2]}})
    am.validate(full)
    red = am.redact(full, components=["tool:issue-refund"])
    am.validate(red)


def test_back_reference_for_cycles(full):
    full["components"].append({"type": "sub_agent", "id": "parent", "spec": {"role": "escalation", "back_reference": "urn:agent:customer-support"}})
    am.validate(full)


def test_policy_validation():
    from agent_manifest.validate import validate_policy

    with pytest.raises(am.ValidationError):
        validate_policy({"policy_version": "0.1", "id": "x", "tiers": [], "default_tier": 0, "rules": []})


def test_mcp_tool_needs_provider(full):
    comp(full, "tool", "crm-note")["spec"].pop("provider_ref")
    assert any("provider_ref" in e for e in errors(full))
