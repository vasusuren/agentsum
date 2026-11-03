"""Generate test-vectors/vectors.json (golden vectors for other implementations).

The file is committed; tests assert the library reproduces it exactly. Only
regenerate when the hashing scheme intentionally changes (which requires a new
hash_scheme identifier, see SPEC.md §5.6).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent_manifest import canonical, jcs  # noqa: E402
from agent_manifest.manifest import Manifest  # noqa: E402

JCS_CASES = [
    # (description, JSON input text)
    ("RFC 8785 §3.2.2 example", '{"numbers":[333333333.33333329,1E30,4.50,2e-3,0.000000000000000000000000001],"string":"\\u20ac$\\u000F\\u000aA\'\\u0042\\u0022\\u005c\\\\\\"\\/","literals":[null,true,false]}'),
    ("key ordering by UTF-16 code units", '{"\\u20ac":"Euro","\\r":"CR","\\ud83d\\ude00":"Smiley","1":"One","\\u0080":"Ctrl","\\u00f6":"o-umlaut","a":"a"}'),
    ("numbers: zero, negative zero, extremes", "[0,-0,5e-324,-5e-324,1.7976931348623157e308,9007199254740992,-9007199254740992]"),
    ("numbers: exponent switch points", "[1e21,999999999999999900000,1e-6,1e-7,0.1,100,1.5,295147905179352830000]"),
    ("nested and empty containers", '{"b":[],"a":{},"c":[{"z":1,"y":[2,{}]}]}'),
]

TEXT_CASES = [
    ("plain", "Hello, world."),
    ("CRLF and CR normalized to LF", "line one\r\nline two\rline three\n"),
    ("NFC: decomposed e + combining acute", "café"),
    ("BOM stripped", "﻿You are a helpful assistant."),
    ("whitespace is preserved", "  indented\n\n\ttabbed  \n"),
    ("template placeholders hashed verbatim", "Hello {{name}}, your order {{order_id}} shipped."),
]

LEAF_CASES = [
    {
        "description": "prompt with inline text (folded to content_hash)",
        "component": {"type": "prompt", "id": "system", "spec": {"kind": "system", "template": {"inline_text": "You are a helpful assistant.\r\n", "uri": "file://ignored"}, "variables": ["b", "a", "a"]}},
    },
    {
        "description": "same prompt published hash-only: identical leaf",
        "component": {"type": "prompt", "id": "system", "spec": {"kind": "system", "template": {"content_hash": canonical.text_content_hash("You are a helpful assistant.\n")}, "variables": ["a", "b"]}},
    },
    {
        "description": "hosted model, declared reference, null and annotations ignored",
        "component": {"type": "model", "id": "primary", "spec": {"provider": "p", "model_id": "m", "role": "primary", "snapshot": None, "parameters": {"temperature": 0.7, "stop_sequences": ["\n\n", "END"]}}, "annotations": {"note": "not hashed"}},
    },
    {
        "description": "tool with privileges and an extension",
        "component": {
            "type": "tool", "id": "refund",
            "spec": {"name": "refund", "source": "http_api",
                     "interface": {"input_schema": {"inline_json": {"type": "object", "properties": {"amount": {"type": "number"}}}}},
                     "privileges": {"side_effect": "financial", "data_access": {"level": "confidential", "categories": ["personal", "financial"]},
                                    "approval": {"mode": "human_in_the_loop", "threshold": {"amount": 100, "currency": "EUR"}},
                                    "limits": {"spend": [{"amount": 500, "currency": "EUR", "per": "transaction"}]}}},
            "extensions": {"example.org/risk": {"owner_ack": True}},
        },
    },
]

MANIFEST_CASES = [
    {"description": "empty component list", "manifest": {"spec_version": "0.1", "components": []}},
    {
        "description": "two groups; metadata does not affect the root",
        "manifest": {"spec_version": "0.1", "metadata": {"name": "demo"}, "components": [LEAF_CASES[0]["component"], LEAF_CASES[2]["component"], LEAF_CASES[3]["component"]]},
    },
]


def main() -> None:
    out: dict = {
        "hash_scheme": canonical.HASH_SCHEME,
        "domain_tags": {"leaf": canonical.LEAF_TAG.decode(), "group": canonical.GROUP_TAG.decode(), "root": canonical.ROOT_TAG.decode()},
        "jcs": [], "text": [], "leaf": [], "manifest": [],
    }
    for desc, text in JCS_CASES:
        out["jcs"].append({"description": desc, "input": text, "canonical": jcs.canonicalize(jcs.loads_strict(text))})
    for desc, text in TEXT_CASES:
        out["text"].append({"description": desc, "input": text, "normalized": canonical.normalize_text(text), "content_hash": canonical.text_content_hash(text)})
    for case in LEAF_CASES:
        c = case["component"]
        out["leaf"].append({**case, "canonical_body": jcs.canonicalize(canonical.leaf_body(c)), "leaf_hash": canonical.leaf_hash(c)})
    for case in MANIFEST_CASES:
        m = Manifest(case["manifest"])
        out["manifest"].append({**case, "group_hashes": dict(sorted(m.group_hashes().items())), "root_hash": m.root_hash()})
    (ROOT / "test-vectors" / "vectors.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
