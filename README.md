# AgentSum

*A vendor-neutral fingerprint for AI agents.*

An agent is a composite: models, prompts, tools with privileges, retrieval, memory, guardrails, orchestration, autonomy rules, sub-agents. Any of these can change independently, and often weekly. Today there is no standard way to answer:

- *What exactly was this agent when it was approved, tested or insured?*
- *What has changed since, and how material is that change?*
- *Which version of the agent produced this run?*

AgentSum describes an agent as typed components. It hashes each component independently and combines the hashes into one **root hash** (a Merkle tree). Swapping one component changes the root, a diff shows exactly which component changed (including whether a tool's privileges went **up** or **down**), and a data-only policy classifies the change into a **tier**:

| Tier | Meaning | Examples (default policy) |
|---|---|---|
| 0 | No behavioral effect | metadata, runtime image |
| 1 | Bounded change | prompt edit, same-family model bump, corpus refresh |
| 2 | Material change | different model or provider, new tool, schema change, guardrail weakened |
| 3 | Risk-scope change | privilege escalation, approval removed, autonomy loosened |

Manifests can be shared **without leaking content**: prompts, schemas or whole components can be published as hashes only, the root hash stays the same, and the holder can later reveal the content and anyone can recompute it.

## Contents

| Path | What |
|---|---|
| [`SPEC.md`](SPEC.md) | The specification (normative) |
| [`schema/`](schema/) | JSON Schemas (draft 2020-12) for manifests and change policies |
| [`policies/default.json`](policies/default.json) | Default change-tier policy; [`strict-example.json`](policies/strict-example.json) shows an organization-specific one |
| [`agentsum/`](agentsum/) | Python reference library and `agentsum` CLI |
| [`examples/`](examples/) | Three framework-neutral agents, each with `v1`, `v2`, expected `diff.json` and `tier.json` |
| [`examples/coding-agent-benchmark/`](examples/coding-agent-benchmark/) | Worked exercise: two coding agents from a benchmark study, with three diffs covering Tiers 1, 2 and 3 |
| [`test-vectors/vectors.json`](test-vectors/vectors.json) | Golden vectors for other implementations |
| [`PRIOR_ART.md`](PRIOR_ART.md) | How this relates to OTel GenAI, CycloneDX, SPDX, MCP, AIUC-1, ISO 42001, EU AI Act, Sigstore/in-toto, OWASP, A2A, … |
| [`DECISIONS.md`](DECISIONS.md) | Design decisions and open questions |

## 5-minute quickstart

Requires Python 3.11+.

```bash
git clone <this repository> && cd <repository>
python3 -m venv .venv && . .venv/bin/activate
pip install '.[test]'
```

**1. Fingerprint an agent**

```console
$ agentsum hash examples/customer-support/v1.json
sha256:77eaf5ccce3439e020f87d1c9ce60c59d9e77c7dde55a3226949cc97f6deafbe
  sha256:4c2735d4…  autonomy_policy:default
  sha256:712c03b6…  data_source:help-center
  …
```

The first line is the root hash, followed by one leaf hash per component. `--json` adds group hashes and expands sub-agents.

**2. See what changed**

```console
$ agentsum diff examples/customer-support/v1.json examples/customer-support/v2.json
~ metadata
    metadata.changed: metadata.updated_at added (2026-10-20T09:00:00Z); metadata.version_label: 1.0.0 -> 1.1.0
~ autonomy_policy:default
    autonomy_policy.weakened: approval checkpoint 'issue_refund' removed
~ tool:issue-refund
    tool.approval.weakened: approval human_in_the_loop (≥100 EUR) -> none
    tool.limits.escalated: spend limit EUR/transaction 500 -> 2000
```

**3. Classify the change**

```console
$ agentsum classify examples/customer-support/v1.json examples/customer-support/v2.json --policy policies/default.json
Tier 3 — Risk-scope change   (policy agentsum-default 0.1.0)
  [T3] tool:issue-refund  tool.approval.weakened
       approval human_in_the_loop (≥100 EUR) -> none
       rule tool-approval-weakened: Human approval removed, weakened or changed in an undetermined direction
  …
```

Add `--json` for machine-readable output, and `--fail-at 2` to make CI fail on material changes. Try the other examples:

```bash
agentsum classify examples/document-qa/v1.json examples/document-qa/v2.json   # Tier 1: corpus refresh + prompt edit
agentsum classify examples/procurement/v1.json examples/procurement/v2.json   # Tier 2: planner model provider swap,
                                                                         # reported at sub_agent:planner/model:planner-llm
```

**4. Share without leaking**

```bash
agentsum redact examples/customer-support/v1.json --component tool:issue-refund > public.json
agentsum hash public.json                                      # same root hash, no prompt text, refund tool hash-only
agentsum verify public.json examples/customer-support/v1.json  # reveal and recompute: "match sha256:…"
```

**5. Use the library**

```python
import agentsum as am

a = am.load_manifest("examples/procurement/v1.json")
b = am.load_manifest("examples/procurement/v2.json")
am.validate(a)
print(am.root_hash(a))
result = am.classify(am.diff(a, b), am.load_policy())   # default policy if no path given
print(result.tier, [(r.path, r.facet) for r in result.reasons])
```

**6. Run the tests**

```bash
pytest
```

## Writing a manifest

A minimal agent:

```json
{
  "spec_version": "0.1",
  "metadata": { "name": "hello agent" },
  "components": [
    { "type": "model", "id": "primary",
      "spec": { "provider": "example-provider", "model_id": "chat-m", "family": "chat", "role": "primary" } },
    { "type": "prompt", "id": "system",
      "spec": { "kind": "system", "template": { "inline_text": "You are a helpful assistant." } } },
    { "type": "tool", "id": "search",
      "spec": { "name": "search", "source": "http_api", "interface": {},
                "privileges": { "side_effect": "read", "data_access": { "level": "public" },
                                "approval": { "mode": "none" } } } }
  ]
}
```

Things worth knowing:

- `metadata` never affects hashes.
- Keep component `id`s stable across versions so that diffs line up.
- Content can be inline (`inline_text`, `inline_json`) or by hash (`content_hash`), which hash identically. Things you cannot hash, such as hosted models or third-party APIs, are `declared_ref`s.
- Embedded sub-agents must carry their own `root_hash`. `agentsum.fill_root_hashes(doc)` computes it for you.

## Design in one paragraph

Manifests are canonicalized with RFC 8785 (JCS) plus a few generic rules: inline content folds to its SHA-256, arrays of strings are sets, nulls are dropped, and strings are normalized to NFC. Hashing is therefore deterministic across machines and implementations, and it does not depend on the schema. Leaves, type groups and the root are hashed with distinct domain tags (`agentsum-1/leaf`, `agentsum-1/group`, `agentsum-1/root`). Diffs produce named **facets** (e.g. `tool.side_effect.escalated`), and policies map facets to tiers with glob rules: highest tier wins, unknown facets get a default. See [SPEC.md](SPEC.md).

## Status and scope

v0.1 draft for review. Out of scope for now: signing sidecar, gateway, runtime attestation, hosted service, dashboards. The spec defines where these plug in: OpenTelemetry attributes, in-toto/Sigstore signing, attestation levels (SPEC §10).

The reference library makes no network calls and collects no telemetry. Its dependencies are `jsonschema` and `click`.

## License

Copyright 2026 Vasudevan Surendran.

- **Code and machine-readable files** (the `agentsum` library, JSON Schemas, policies, examples, test vectors, scripts, tests): [Apache-2.0](LICENSE).
- **Specification and prose** ([SPEC.md](SPEC.md), [PRIOR_ART.md](PRIOR_ART.md), [DECISIONS.md](DECISIONS.md)): [CC-BY-4.0](LICENSE-SPEC).

The schemas, default policy and test vectors are under Apache-2.0 so that other implementations can embed them directly.
