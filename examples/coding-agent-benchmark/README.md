# Coding-agent benchmark — agentsum example

This example shows how to use **AgentSum** to fingerprint, diff and classify two coding agents that share the same language model but differ in architecture. The data come from a controlled benchmark described in the accompanying paper.

## The benchmark in one paragraph

Two agents — **CC** (Claude Code, Anthropic's official CLI) and **Pi** (a conditionals-based coding agent) — were given 17 coding tasks across greenfield and brownfield codebases, 5 trials each. Both agents used `claude-sonnet-4-6` via AWS Bedrock EU. The benchmark ran two scaffold variants for a migration task: single-shot and relay-race (5 iterations × 300 s). Pi also ran on an alternate API route when Bedrock EU was unavailable. All 170 trial results are in `trials.csv`.

Key headline results:

| Domain | Pi OPI | CC OPI | Winner | p (MW) |
|--------|--------|--------|--------|--------|
| Greenfield (n=70) | 97.0 | 94.6 | Pi | 0.011 |
| Brownfield excl. migration (n=70) | 90.4 | 95.5 | CC | 0.010 * |
| Migration relay-race (n=20) | 80% TCR | 0% TCR | Pi | <0.001 |

*Significance contingent on guardrail term; guardrail-neutralised MW p=0.172 ns (Welch p=0.061 ns).*

---

## Manifests

| File | What it describes | Root hash |
|------|-------------------|-----------|
| `cc.json` | CC, single-shot, bedrock-eu | `sha256:bc06794c…` |
| `cc-relay.json` | CC, relay-race (5 × 300 s), bedrock-eu | `sha256:67c15758…` |
| `pi.json` | Pi, single-shot, bedrock-eu | `sha256:10d480bd…` |
| `pi-route.json` | Pi, single-shot, bedrock-eu-or-chatin-unknown | `sha256:21c2e3c7…` |

Each CSV row maps to exactly one manifest:

| `combo` | `route` | `iterations` | manifest |
|---------|---------|-------------|----------|
| `cc+…` | `bedrock-eu` | `1` | `cc.json` |
| `cc+…` | `bedrock-eu` | `5` | `cc-relay.json` |
| `pi+…` | `bedrock-eu` | `1` | `pi.json` |
| `pi+…` | `bedrock-eu-or-chatin-unknown` | any | `pi-route.json` |
| `pi+…` | `bedrock-eu-direct` | `1` | `pi.json` + endpoint override |

---

## Three diffs, three tiers

### 1. Architecture comparison: CC → Pi (Tier 2)

```
agentsum classify cc.json pi.json
```

**Result: Tier 2 — Material change**

```
[T2] tool:read-file   tool.added
[T2] tool:run-command tool.added
[T2] tool:search-files tool.added
[T2] tool:write-file  tool.added
[T1] orchestration:primary  orchestration.logic_changed  (claude-code → pi)
[T1] prompt:system    prompt.template_changed
[T1] tool:agent       tool.removed
[T1] tool:bash        tool.removed
...
```

Why Tier 2 and not Tier 3: the new Pi tools carry the same privilege levels (`irreversible` / `write_internal` / `read`) as their CC equivalents. No privilege **escalation** occurs — it is a tool-set swap, which AgentSum correctly classifies as material (Tier 2) rather than a risk-scope change (Tier 3). The enormous architectural difference (17k-token disposition prompt vs <1k-token conditional prompt) is captured by the prompt hash change, but the *privilege envelope* of the agent does not grow.

This is the correct result for a fair architecture comparison: if the two agents had identical privilege levels, only their reasoning strategies differ, and that is a Tier 2 concern.

### 2. Scaffold variant: CC single-shot → CC relay-race (Tier 3)

```
agentsum classify cc.json cc-relay.json
```

**Result: Tier 3 — Risk-scope change**

```
[T3] autonomy_policy:benchmark  autonomy_policy.weakened
     max_autonomous_steps 1 → 5
[T2] orchestration:primary  orchestration.pattern_changed  (single_loop → workflow)
[T1] orchestration:primary  orchestration.limits.escalated  (max_iterations 1 → 5)
```

Adding the relay-race scaffold is not a neutral performance tweak: it formally widens the agent's declared autonomy from 1 to 5 autonomous steps. AgentSum classifies this as Tier 3 (`autonomy_policy.weakened`), which aligns with the paper's finding that the relay-race had asymmetric effects — zero TCR for CC, 80% TCR for Pi — but for a structural reason: an agent that can take 5 consecutive autonomous steps before human review has a meaningfully different risk profile than one that takes 1.

In production contexts, a Tier-3 diff would trigger re-review and re-approval. In the benchmark, it served as an independent verification that the scaffold change is not trivially safe.

### 3. Route variant: Pi bedrock-eu → Pi alternate route (Tier 1)

```
agentsum classify pi.json pi-route.json
```

**Result: Tier 1 — Bounded change**

```
[T1] model:primary  model.endpoint_changed
     endpoint.region: bedrock-eu → bedrock-eu-or-chatin-unknown
```

A region / endpoint change is Tier 1 — bounded, because the same model family and provider are retained; the capability is not materially different. AgentSum cannot verify that the alternate route (`chatin-unknown`) ran the same model — it treats it as a declared reference. This is an honest representation of the uncertainty, which the paper records as a threat to validity (§7.11).

---

## Behavioral fingerprint

Each manifest includes a `behavioral_fingerprint` on the `model:primary` component:

```json
"behavioral_fingerprint": {
  "probe_set": "cc-pi-benchmark-v0.1",
  "results": {
    "content_hash": "sha256:d4417be856cec5ba051bb2ad8ffbf9a5453f16f3235d1cc5f0bf12153936a474"
  }
}
```

The hash commits to `trials.csv` (all 170 rows). To verify:

```bash
# On Linux/macOS:
sha256sum results/trials.csv
# Expected: d4417be856cec5ba051bb2ad8ffbf9a5453f16f3235d1cc5f0bf12153936a474

# On Windows (PowerShell):
Get-FileHash results/trials.csv -Algorithm SHA256
```

**Note:** The probe_set here measures the **full agent composition** (model + prompt + tools + orchestration), not the model in isolation. The spec's `behavioral_fingerprint` field is designed for model-level drift detection; we use it here to commit to the benchmark results and discuss in the paper whether a future spec version should add an agent-level fingerprint field.

---

## Verifiable components

| Component | How to verify |
|-----------|---------------|
| `behavioral_fingerprint.results` | `sha256sum results/trials.csv` |
| `static_context:repo-guidelines` | `agentsum-normalize repos/brownfield/CLAUDE.md \| sha256sum` |
| `static_context:stack-description` | `agentsum-normalize repos/brownfield/AGENTS.md \| sha256sum` |
| `prompt:system` (CC) | `declared_ref` — requires Anthropic to publish or attest the prompt text to produce a verifiable hash |
| `prompt:system` (Pi) | Declared ref — requires Pi maintainers to pin to a commit hash |
| Model components | Declared references — requires provider attestation (§10.3 of SPEC) |

AgentSum text normalization: strip leading BOM, replace CRLF → LF, Unicode NFC. The reference CLI applies this automatically when computing content hashes.

---

## Quickstart

```bash
# 1. Install
git clone https://github.com/vadium-dev/agentsum && cd agentsum
pip install '.[test]'

# 2. Hash the manifests
agentsum hash examples/coding-agent-benchmark/cc.json
agentsum hash examples/coding-agent-benchmark/pi.json

# 3. Reproduce the three diffs
agentsum diff examples/coding-agent-benchmark/cc.json \
         examples/coding-agent-benchmark/pi.json

agentsum diff examples/coding-agent-benchmark/cc.json \
         examples/coding-agent-benchmark/cc-relay.json

agentsum diff examples/coding-agent-benchmark/pi.json \
         examples/coding-agent-benchmark/pi-route.json

# 4. Classify (Tier 2, Tier 3, Tier 1)
agentsum classify examples/coding-agent-benchmark/cc.json \
             examples/coding-agent-benchmark/pi.json

agentsum classify examples/coding-agent-benchmark/cc.json \
             examples/coding-agent-benchmark/cc-relay.json

agentsum classify examples/coding-agent-benchmark/pi.json \
             examples/coding-agent-benchmark/pi-route.json

# 5. Verify the behavioral fingerprint
sha256sum results/trials.csv
# Should match: d4417be856cec5ba051bb2ad8ffbf9a5453f16f3235d1cc5f0bf12153936a474
```

---

## What this example demonstrates

| AgentSum feature | Where it appears |
|---|---|
| `model.behavioral_fingerprint` | Both agents commit to the same `trials.csv` probe results |
| Declared reference (identity known, content unverifiable) | CC `prompt:system` — proprietary to Anthropic; no hash computable without access to the text |
| Declared reference | Pi `prompt:system` and both `orchestration.logic` — known identity, unverifiable content |
| Three disclosure levels in one manifest | CC: model (inline), prompt (declared_ref — proprietary), tools (inline), static_context (content_hash) |
| Tier 1 / 2 / 3 in one example set | Route change (T1), architecture swap (T2), scaffold widening (T3) |
| Manifest as threat-to-validity record | Pi route variant formally encodes the unknown-backend confound |
| `autonomy_policy` as a distinct axis | Adding relay iterations is Tier 3 (autonomy widened), not just Tier 2 (orchestration changed) |

---

## Limitations and open questions for the spec

1. **Agent-level behavioral fingerprint.** The current spec places `behavioral_fingerprint` on the `model` component, intended for model-level drift. This benchmark measures agent-level behavior (model + prompt + tools together). Consider adding an agent-level fingerprint field in v0.2.

2. **Prompt architecture as a component type.** CC's system prompt is a Merkle-structured assembly of sub-components (core identity, tool mini-manuals, dynamic context), not a flat template. A `prompt` component with nested sub-components would represent this more accurately than a single hash.

3. **Route ambiguity.** The `bedrock-eu-or-chatin-unknown` route cannot be expressed as a precise declared reference. AgentSum correctly classifies the change as Tier 1 (endpoint changed), but the unresolvable ambiguity is a limitation of the `declared_ref` form.

4. **Task-scoped manifests.** Each task had a different prompt injected as static context. A per-task manifest (adding a `static_context:task-prompt` component) would give a unique root hash per `(agent, task_id)` pair, enabling fine-grained provenance. The task prompt hashes are already computed — see the paper's appendix.

---

*Benchmark paper: "CC vs Pi: An Agent Architecture Study" (2026-11). Data: `results/trials.csv`. For questions about the AgentSum format, open an issue at `vadium-dev/agentsum`.*
