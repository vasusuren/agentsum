import json

from click.testing import CliRunner

import agent_manifest as am
from agent_manifest.cli import main

from conftest import EXAMPLES, ROOT

CS = EXAMPLES / "customer-support"


def run(*args):
    return CliRunner().invoke(main, [str(a) for a in args])


def test_hash():
    r = run("hash", CS / "v1.json")
    assert r.exit_code == 0
    assert r.output.splitlines()[0] == am.load_manifest(CS / "v1.json").root_hash()
    assert "tool:issue-refund" in r.output
    j = json.loads(run("hash", CS / "v1.json", "--json").output)
    assert j["root_hash"] == r.output.splitlines()[0]


def test_hash_nested_sub_agents():
    r = run("hash", EXAMPLES / "procurement" / "v1.json")
    assert r.exit_code == 0 and "    sha256:" in r.output and "model:planner-llm" in r.output


def test_diff_text_and_json():
    r = run("diff", CS / "v1.json", CS / "v2.json")
    assert r.exit_code == 0 and "~ tool:issue-refund" in r.output and "tool.approval.weakened" in r.output
    j = json.loads(run("diff", CS / "v1.json", CS / "v2.json", "--json").output)
    assert j == json.loads((CS / "diff.json").read_text())


def test_classify():
    r = run("classify", CS / "v1.json", CS / "v2.json", "--policy", ROOT / "policies" / "default.json")
    assert r.exit_code == 0 and r.output.startswith("Tier 3 — Risk-scope change")
    j = json.loads(run("classify", CS / "v1.json", CS / "v2.json", "--json").output)
    assert j == json.loads((CS / "tier.json").read_text())
    assert run("classify", CS / "v1.json", CS / "v2.json", "--fail-at", "3").exit_code == 3
    qa = EXAMPLES / "document-qa"
    assert run("classify", qa / "v1.json", qa / "v2.json", "--fail-at", "2").exit_code == 0


def test_validate_cmd(tmp_path):
    assert run("validate", CS / "v1.json").output.strip() == "valid"
    bad = json.loads((CS / "v1.json").read_text())
    bad["components"][5]["spec"]["privileges"]["side_effect"] = "kinda-risky"
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(bad))
    r = run("validate", p)
    assert r.exit_code == 1


def test_redact_and_verify(tmp_path):
    r = run("redact", CS / "v1.json", "--component", "tool:issue-refund")
    assert r.exit_code == 0
    pub = tmp_path / "pub.json"
    pub.write_text(r.output)
    assert "Refund all or part" not in r.output
    v = run("verify", pub, CS / "v1.json")
    assert v.exit_code == 0 and v.output.startswith("match")
    v = run("verify", pub, CS / "v2.json")
    assert v.exit_code == 1 and "tool:issue-refund" in v.output
