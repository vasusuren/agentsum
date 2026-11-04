"""The three shipped examples: schema validity, golden diff/tier outputs, expected tiers."""

import json

import jsonschema
import pytest

import agent_manifest as am

from conftest import EXAMPLES, ROOT

NAMES = ["customer-support", "document-qa", "procurement"]
EXPECTED_TIER = {"customer-support": 3, "document-qa": 1, "procurement": 2}


def load_json(p):
    return json.loads(p.read_text(encoding="utf-8"))


BENCH = EXAMPLES / "coding-agent-benchmark"
BENCH_PAIRS = [("cc", "pi", "cc-pi", 2), ("cc", "cc-relay", "cc-scaffold", 3), ("pi", "pi-route", "pi-route", 1)]


def all_manifest_files():
    bench = [BENCH / f"{n}.json" for n in ("cc", "cc-relay", "pi", "pi-route")]
    return sorted(p for p in EXAMPLES.rglob("v*.json")) + bench


@pytest.mark.parametrize("path", all_manifest_files(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_examples_validate(path):
    schema = load_json(ROOT / "schema" / "agent-manifest.schema.json")
    jsonschema.Draft202012Validator(schema).validate(load_json(path))
    am.validate(am.load_manifest(path))


@pytest.mark.parametrize("path", sorted((ROOT / "policies").glob("*.json")), ids=lambda p: p.name)
def test_policies_validate(path):
    schema = load_json(ROOT / "schema" / "change-policy.schema.json")
    jsonschema.Draft202012Validator(schema).validate(load_json(path))


@pytest.mark.parametrize("name", NAMES)
def test_golden_outputs(name):
    ex = EXAMPLES / name
    a, b = am.load_manifest(ex / "v1.json"), am.load_manifest(ex / "v2.json")
    d = am.diff(a, b)
    assert d.to_dict() == load_json(ex / "diff.json")
    t = am.classify(d)
    assert t.to_dict() == load_json(ex / "tier.json")
    assert t.tier == EXPECTED_TIER[name]


def test_customer_support_reasons():
    t = load_json(EXAMPLES / "customer-support" / "tier.json")
    got = {(r["path"], r["facet"]) for r in t["reasons"] if r["tier"] == 3}
    assert ("tool:issue-refund", "tool.limits.escalated") in got
    assert ("tool:issue-refund", "tool.approval.weakened") in got


def test_document_qa_reasons():
    t = load_json(EXAMPLES / "document-qa" / "tier.json")
    assert {r["facet"] for r in t["reasons"]} == {
        "data_source.snapshot_changed", "prompt.template_changed", "retrieval.index_changed", "metadata.changed"}


def test_procurement_change_in_sub_tree():
    t = load_json(EXAMPLES / "procurement" / "tier.json")
    top = [r for r in t["reasons"] if r["tier"] == 2]
    assert [(r["path"], r["facet"]) for r in top] == [("sub_agent:planner/model:planner-llm", "model.provider_changed")]


def test_public_variants_share_root_and_tier():
    ex = EXAMPLES / "customer-support"
    for v in ("v1", "v2"):
        assert am.load_manifest(ex / f"{v}.public.json").root_hash() == am.load_manifest(ex / f"{v}.json").root_hash()
        assert "inline_text" not in (ex / f"{v}.public.json").read_text()
    pub = am.classify(am.diff(am.load_manifest(ex / "v1.public.json"), am.load_manifest(ex / "v2.public.json")))
    assert pub.to_dict() == load_json(ex / "tier.public.json")
    assert pub.tier == 3
    assert any(r.facet == "tool.opaque_change" for r in pub.reasons)


@pytest.mark.parametrize("a,b,suffix,tier", BENCH_PAIRS, ids=[p[2] for p in BENCH_PAIRS])
def test_coding_agent_benchmark(a, b, suffix, tier):
    d = am.diff(am.load_manifest(BENCH / f"{a}.json"), am.load_manifest(BENCH / f"{b}.json"))
    assert d.to_dict() == load_json(BENCH / f"diff-{suffix}.json")
    t = am.classify(d)
    assert t.to_dict() == load_json(BENCH / f"tier-{suffix}.json")
    assert t.tier == tier


def test_coding_agent_benchmark_roots_match_readme():
    readme = (BENCH / "README.md").read_text(encoding="utf-8")
    for name in ("cc", "cc-relay", "pi", "pi-route"):
        root = am.load_manifest(BENCH / f"{name}.json").root_hash()
        assert f"`{root[:15]}…`" in readme, name
