"""Golden vectors: fixed input -> fixed output, shared with other implementations."""

import hashlib
import json

import pytest

from agentsum import canonical, jcs
from agentsum.manifest import Manifest

from conftest import ROOT

VECTORS = json.loads((ROOT / "test-vectors" / "vectors.json").read_text(encoding="utf-8"))


def test_scheme():
    assert VECTORS["hash_scheme"] == canonical.HASH_SCHEME == "agentsum-1"


@pytest.mark.parametrize("case", VECTORS["jcs"], ids=lambda c: c["description"])
def test_jcs_vectors(case):
    assert jcs.canonicalize(jcs.loads_strict(case["input"])) == case["canonical"]


@pytest.mark.parametrize("case", VECTORS["text"], ids=lambda c: c["description"])
def test_text_vectors(case):
    assert canonical.normalize_text(case["input"]) == case["normalized"]
    assert canonical.text_content_hash(case["input"]) == case["content_hash"]
    # content hashes are plain SHA-256 of the normalized UTF-8 bytes (sha256sum-compatible)
    assert case["content_hash"] == "sha256:" + hashlib.sha256(case["normalized"].encode()).hexdigest()


@pytest.mark.parametrize("case", VECTORS["leaf"], ids=lambda c: c["description"])
def test_leaf_vectors(case):
    c = case["component"]
    assert jcs.canonicalize(canonical.leaf_body(c)) == case["canonical_body"]
    assert canonical.leaf_hash(c) == case["leaf_hash"]
    expected = "sha256:" + hashlib.sha256(b"agentsum-1/leaf\x00" + case["canonical_body"].encode()).hexdigest()
    assert case["leaf_hash"] == expected


def test_inline_and_hash_only_leaf_identical():
    assert VECTORS["leaf"][0]["leaf_hash"] == VECTORS["leaf"][1]["leaf_hash"]


@pytest.mark.parametrize("case", VECTORS["manifest"], ids=lambda c: c["description"])
def test_manifest_vectors(case):
    m = Manifest(case["manifest"])
    assert dict(sorted(m.group_hashes().items())) == case["group_hashes"]
    assert m.root_hash() == case["root_hash"]


def test_root_construction_by_hand():
    """Recompute a root from first principles, independent of the library's Merkle code."""
    case = VECTORS["manifest"][1]
    leaves: dict[str, list] = {}
    for lc in VECTORS["leaf"]:
        if lc["component"] in case["manifest"]["components"]:
            leaves.setdefault(lc["component"]["type"], []).append({"hash": lc["leaf_hash"], "id": lc["component"]["id"]})
    groups = []
    for t in sorted(leaves):
        body = '{"leaves":' + jcs.canonicalize(sorted(leaves[t], key=lambda e: e["id"])) + ',"type":' + jcs.canonicalize(t) + "}"
        groups.append({"hash": "sha256:" + hashlib.sha256(b"agentsum-1/group\x00" + body.encode()).hexdigest(), "type": t})
    root_body = '{"groups":' + jcs.canonicalize(groups) + ',"hash_scheme":"agentsum-1"}'
    assert "sha256:" + hashlib.sha256(b"agentsum-1/root\x00" + root_body.encode()).hexdigest() == case["root_hash"]


def test_example_roots_pinned():
    """Pin example roots so accidental changes to canonicalization are caught."""
    from agentsum import load_manifest

    pinned = {
        "customer-support": "sha256:77eaf5ccce3439e020f87d1c9ce60c59d9e77c7dde55a3226949cc97f6deafbe",
        "document-qa": "sha256:e058b338c915e36821247d34e1fd1600ac1d829d039f0a1743de3fdd38536d88",
        "procurement": "sha256:648a722fee9beda1c85a43206d7de989f623b81f5d9f9daeb25148a4051ff897",
    }
    for name, root in pinned.items():
        assert load_manifest(ROOT / "examples" / name / "v1.json").root_hash() == root, name
