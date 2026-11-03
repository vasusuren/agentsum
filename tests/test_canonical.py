"""Canonicalization stability and hash determinism."""

import copy
import json
import random

import pytest

import agent_manifest as am
from agent_manifest import canonical

from conftest import comp


def test_deterministic_repeated(full):
    assert len({am.root_hash(full) for _ in range(5)}) == 1


def test_component_order_irrelevant(full):
    shuffled = copy.deepcopy(full)
    random.Random(7).shuffle(shuffled["components"])
    assert am.root_hash(shuffled) == am.root_hash(full)


def test_key_order_and_formatting_irrelevant(full):
    def reorder(v):
        if isinstance(v, dict):
            return {k: reorder(v[k]) for k in reversed(list(v))}
        if isinstance(v, list):
            return [reorder(i) for i in v]
        return v

    reparsed = json.loads(json.dumps(reorder(full), indent=7))
    assert am.root_hash(reparsed) == am.root_hash(full)


def test_metadata_attestation_annotations_not_hashed(full):
    before = am.root_hash(full)
    full["metadata"] = {"name": "renamed", "owner": "someone else"}
    full["attestation"] = {"level": "attested_runtime"}
    comp(full, "tool", "issue-refund")["annotations"] = {"reviewer": "x"}
    assert am.root_hash(full) == before


def test_string_arrays_are_sets(full):
    before = am.root_hash(full)
    p = comp(full, "prompt", "system")["spec"]
    p["variables"] = ["locale", "customer_name", "locale"]
    assert am.root_hash(full) == before


def test_object_arrays_keep_order(full):
    before = am.root_hash(full)
    spend = comp(full, "tool", "issue-refund")["spec"]["privileges"]["limits"]["spend"]
    spend.reverse()
    assert am.root_hash(full) != before


def test_null_equals_absent(full):
    before = am.root_hash(full)
    comp(full, "model", "primary")["spec"]["endpoint"]["deployment"] = None
    assert am.root_hash(full) == before


def test_inline_text_vs_content_hash_vs_uri(full):
    before = am.root_hash(full)
    t = comp(full, "prompt", "system")["spec"]["template"]
    h = canonical.text_content_hash(t["inline_text"])
    t["uri"] = "s3://bucket/prompts/system.txt"
    assert am.root_hash(full) == before
    t["content_hash"] = h
    assert am.root_hash(full) == before
    del t["inline_text"]
    assert am.root_hash(full) == before


def test_inline_json_vs_content_hash(full):
    before = am.root_hash(full)
    s = comp(full, "tool", "issue-refund")["spec"]["interface"]["input_schema"]
    s["content_hash"] = canonical.json_content_hash(s.pop("inline_json"))
    assert am.root_hash(full) == before


def test_text_normalization(full):
    before = am.root_hash(full)
    t = comp(full, "prompt", "system")["spec"]["template"]
    t["inline_text"] = "﻿" + t["inline_text"].replace("\n", "\r\n")
    assert am.root_hash(full) == before
    t["inline_text"] = t["inline_text"] + " "
    assert am.root_hash(full) != before  # whitespace is significant


def test_nfc_everywhere():
    a = {"spec_version": "0.1", "components": [{"type": "data_source", "id": "d", "spec": {"name": "café", "kind": "web", "classification": {"level": "public"}}}]}
    b = copy.deepcopy(a)
    b["components"][0]["spec"]["name"] = "café"
    assert am.root_hash(a) == am.root_hash(b)


def test_extensions_hashed(full):
    before = am.root_hash(full)
    comp(full, "tool", "issue-refund")["extensions"] = {"example.org/risk": {"rating": "high"}}
    after = am.root_hash(full)
    assert after != before
    comp(full, "tool", "issue-refund")["extensions"] = {}
    assert am.root_hash(full) == before  # empty extensions == absent


def test_type_and_id_in_leaf():
    spec = {"kind": "system", "template": {"inline_text": "x"}}
    a = canonical.leaf_hash({"type": "prompt", "id": "a", "spec": spec})
    b = canonical.leaf_hash({"type": "prompt", "id": "b", "spec": spec})
    c = canonical.leaf_hash({"type": "static_context", "id": "a", "spec": spec})
    assert len({a, b, c}) == 3


def test_domain_separation():
    m = am.from_dict({"spec_version": "0.1", "components": [{"type": "prompt", "id": "a", "spec": {"kind": "system", "template": {"inline_text": "x"}}}]})
    leaf = m.leaves()[("prompt", "a")]
    assert leaf not in (m.group_hashes()["prompt"], m.root_hash())


def test_hash_mismatch_detected(full):
    t = comp(full, "prompt", "system")["spec"]["template"]
    t["content_hash"] = "sha256:" + "0" * 64
    with pytest.raises(am.HashMismatchError):
        am.root_hash(full)


def test_leaf_hash_stub_and_mismatch(full):
    before = am.root_hash(full)
    red = am.redact(full, content=False, components=["tool:issue-refund"])
    assert "spec" not in comp(red, "tool", "issue-refund")
    assert am.root_hash(red) == before
    c = comp(full, "tool", "issue-refund")
    c["leaf_hash"] = "sha256:" + "1" * 64
    with pytest.raises(am.HashMismatchError):
        am.root_hash(full)


def test_redaction_preserves_root_recursively(full):
    before = am.root_hash(full)
    red = am.redact(full)
    assert "inline_text" not in json.dumps(red) and "inline_json" not in json.dumps(red)
    assert am.root_hash(red) == before
    assert am.root_hash(am.redact(full, drop_embedded=True)) == before


def test_sub_agent_root_binding(full):
    before = am.root_hash(full)
    c = comp(full, "sub_agent", "helper")
    c["manifest"]["components"][1]["spec"]["template"]["inline_text"] = "Help more."
    with pytest.raises(am.HashMismatchError):
        am.root_hash(full)
    fixed = am.fill_root_hashes(full)
    assert am.root_hash(fixed) != before


def test_component_hashes_structure(full):
    h = am.component_hashes(full)
    assert h["root_hash"] == am.root_hash(full)
    assert set(h["groups"]) == {c["type"] for c in full["components"]}
    assert "sub_agent:helper" in h["components"] and "helper" in h["sub_agents"]
    assert all(v.startswith("sha256:") and len(v) == 71 for v in h["components"].values())


def test_spec_version_patch_does_not_change_root(full):
    before = am.root_hash(full)
    full["spec_version"] = "0.1.3"
    assert am.root_hash(full) == before
