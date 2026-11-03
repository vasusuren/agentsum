from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"

SUB_AGENT = {
    "spec_version": "0.1",
    "metadata": {"name": "helper"},
    "components": [
        {"type": "model", "id": "m", "spec": {"provider": "p", "model_id": "small", "family": "f", "role": "executor"}},
        {"type": "prompt", "id": "system", "spec": {"kind": "system", "template": {"inline_text": "Help."}}},
    ],
}


def _full() -> dict:
    """A manifest with at least one component of every core type."""
    base = json.loads((EXAMPLES / "customer-support" / "v1.json").read_text())
    comps = base["components"]
    comps.append(
        {"type": "tool_provider", "id": "crm-mcp", "spec": {"kind": "mcp_server", "name": "crm", "version": "1.0.0", "transport": "stdio",
                                                            "package": {"content_hash": "sha256:" + "ab" * 32}}}
    )
    comps.append(
        {"type": "tool", "id": "crm-note", "spec": {
            "name": "add_note", "source": "mcp", "provider_ref": "crm-mcp",
            "interface": {"input_schema": {"inline_json": {"type": "object"}}},
            "privileges": {"side_effect": "write_internal", "data_access": {"level": "internal"}, "approval": {"mode": "none"}}}}
    )
    comps.append(
        {"type": "static_context", "id": "refund-policy", "spec": {"name": "Refund policy", "injection": "system_prompt",
                                                                   "content": {"inline_text": "Refunds within 30 days."}}}
    )
    from agent_manifest import fill_root_hashes

    comps.append({"type": "sub_agent", "id": "helper", "spec": {"role": "helper", "invocation": "delegate"}, "manifest": copy.deepcopy(SUB_AGENT)})
    return fill_root_hashes(base)


@pytest.fixture
def full() -> dict:
    return _full()


def comp(doc: dict, ctype: str, cid: str) -> dict:
    for c in doc["components"]:
        if c["type"] == ctype and c["id"] == cid:
            return c
    raise KeyError(f"{ctype}:{cid}")
