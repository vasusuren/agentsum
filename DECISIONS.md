# Decisions log

Each entry has a status:

- **Decided**: settled for v0.1.
- **Provisional**: a working choice made to unblock the build; it needs Vasu's confirmation.
- **Open**: needs Vasu's input; nothing depends on it yet.

## Open questions for Vasu (from brief §9)

| # | Question | Working choice in this draft | What is needed |
|---|---|---|---|
| Q-01 | **Spec name** | "Agent Manifest Format (AMF)", working title. CLI `amf`, package `agent_manifest`. | The name collides with **agent-manifest.org "Agent Manifest" v1.0** (CC-BY-4.0, Zenodo DOI, different scope). Candidates checked with no collision found: **AgentSum** (checksum for agents; matches this repo's name), *Agent Composition Fingerprint (ACF)*. Several other "agent spec/manifest" names are taken (Oracle Agent Spec, AgentSpec paper, AAIF, IntentWeb AgentManifest, ABOM). Recommendation: AgentSum, keeping "agent manifest" as the generic noun for the document. Renaming touches the title, the schema `$id` URNs, the CLI name and the package name. |
| Q-02 | **License** | Apache-2.0 for code (in `pyproject.toml`), CC-BY-4.0 for the spec text (stated in SPEC.md). LICENSE files are not yet added. | Confirm, then add `LICENSE` (Apache-2.0) and `LICENSE-spec` (CC-BY-4.0). |
| Q-03 | **Prompt whitespace normalization** | Strict: only BOM, line endings and NFC are normalized (D-05). Whitespace-only edits are *detected* (`prompt.template_whitespace_changed`) when content is visible, and the default policy keeps them at Tier 1. | Confirm strict hashing. Alternatives: (a) also strip trailing whitespace per line; (b) default whitespace-only changes to Tier 0. |
| Q-04 | **Tool privilege granularity** | Per tool. Tools whose operations differ materially SHOULD be split into separate tool components (SPEC §4.3). | Decide whether v0.2 adds optional per-operation privileges (`privileges.operations[]`), e.g. for multi-action APIs and MCP servers. Splitting works today, but mirrors the API less faithfully. |
| Q-05 | **Where to publish / upstream** | Repository `vadium-dev/agentsum`. No outreach done. | (a) Personal account or a neutral org; the repo currently sits under an org whose name could be read as branding, so consider moving it to a neutral org for vendor-neutral positioning. (b) Whether and when to propose the OTel attributes (SPEC §10.1) upstream, and whether to engage OWASP AOS/ACS early (PRIOR_ART §3). |

## Open questions from the coding-agent benchmark (v0.2 candidates)

Raised by the worked exercise in [`examples/coding-agent-benchmark/`](examples/coding-agent-benchmark/). v0.1 handles each case with a workaround; none of them blocks v0.1.

| # | Question | How v0.1 handles it | Options for v0.2 |
|---|---|---|---|
| Q-06 | **Agent-level behavioural fingerprint.** `behavioral_fingerprint` sits on `model` and is meant for model-level drift. The benchmark measures the whole agent (model + prompt + tools + orchestration). | The benchmark puts the fingerprint on `model:primary` and explains in an annotation that it covers the full composition. A diff therefore reports a results change as `model.behavior_fingerprint_changed`, which misattributes it. | (a) A new `evaluation` component type: `{probe_set, scope: model\|agent, results}` with its own facets. It is still hashed, so new results change the root. (b) Keep evaluation results *outside* the root, as a signed statement that references the root (SPEC §10.2). Then re-running an evaluation does not change the agent's identity. Option (b) separates "what the agent is" from "how it scored", and is probably the right default. (a) suits cases where the fingerprint is part of what was approved. |
| Q-07 | **Structured prompts.** CC's system prompt is assembled from parts (core identity, tool mini-manuals, dynamic context), not one flat template. One hash hides which part changed. | One `prompt` component with a single `declared_ref`. Assemblies can already be split into several `prompt` components (one per part, linked via `applies_to`), but nothing records their order or how they are assembled. | (a) `prompt.parts: [{ref, position}]`, an ordered list of other prompt ids, so the assembly is hashed and each part diffs on its own. (b) A guideline only: "one prompt component per independently changing part". (a) is cheap and keeps diffs precise. Dynamic per-session context must stay out of the hash in either case (template, not runtime text, per §4.2). |
| Q-08 | **Ambiguous routes.** The `bedrock-eu-or-chatin-unknown` route cannot be stated precisely. The backend per trial was not recorded. | A free-text `endpoint.region`, classified as `model.endpoint_changed` (Tier 1). The ambiguity is visible only to a human reading the string. | (a) Allow a set of candidate values: `endpoint.candidates: [...]`, meaning "one of these, unknown which". (b) An explicit `assurance: declared \| unknown` marker on declared references. A diff could then flag "now unknown", and policies could tier it higher. A known-unknown is worth recording in a structured way, because it is exactly the kind of threat to validity an auditor needs to see. |
| Q-09 | **Task-scoped manifests.** Each benchmark task injected a different task prompt. A root per `(agent, task)` pair would give fine-grained provenance. | Not modelled: the manifests describe the agent across all tasks. | (a) A convention: a task manifest = agent manifest + one `static_context:task-prompt` component. This works today and needs no spec change. (b) A formal "overlay" mechanism: a base root plus additional components → a derived root, recorded per run via `gen_ai.agent.manifest.root_hash` (§10.1). Start with (a) as documented guidance. Consider (b) only if overlays become common (e.g. per-tenant configuration). |

## Decisions

**D-01: Build a standalone small spec, mapped to existing standards (Provisional).**
Research found no standard that covers per-component hashing, a Merkle root, directional diffs and change tiers (PRIOR_ART.md). The nearest is OWASP AOS AgBOM / ACS, which provides inventory and change events without a hashing or tier model. Choice: a focused spec that does not duplicate inventory detail (model cards, datasets) and maps to CycloneDX/AgBOM, OTel and in-toto. Revisit if AOS is open to hosting the hashing and tier layer.

**D-02: RFC 8785 (JCS) for canonical JSON, implemented in-house (Decided).**
JCS is the only standardized canonical JSON and is already used by A2A agent-card signing. The reference library implements it (≈150 lines) instead of depending on the `rfc8785` package, whose maintenance activity is low. Number serialization was cross-checked against Node.js `JSON.stringify` on 30,000 values, including random bit patterns, plus all RFC 8785 examples.

**D-03: SHA-256 with an algorithm prefix and a `hash_scheme` identifier (Decided).**
`sha256:<hex>` everywhere. The tree construction is versioned as `amf-1`. The scheme identifier is committed into the root and the domain tags, so a future scheme can never yield colliding roots.

**D-04: Three-level Merkle tree (leaf → type group → root) with domain tags (Decided).**
Domain tags are `amf-1/leaf\0`, `amf-1/group\0` and `amf-1/root\0`. The leaf body includes `type` and `id`. The type-group level costs nothing and allows commitments like "all tools" without the rest. Node bodies are JCS objects rather than concatenated bytes, so they are unambiguous and easy to reproduce in any language.
*Alternative considered:* a binary Merkle tree over all leaves. Rejected: logarithmic inclusion proofs are not needed at agent scale (tens to hundreds of components), and a two-level structure is easier to explain and reimplement.

**D-05: Prompt text: normalize BOM, line endings and NFC only (Provisional, see Q-03).**
Whitespace can change model behaviour (few-shot formatting, code blocks, indentation-sensitive outputs). A missed change is worse than a spurious Tier-1 change. Line endings and NFC are normalized because they come from editors and operating systems, not authors.

**D-06: Inline content and its content hash produce the same leaf (Decided).**
Artifacts are folded to `content_hash` before leaf hashing. This single rule gives privacy-preserving publication (content-redacted manifests keep the root), and lets diffs never carry content.

**D-07: Content hashes have no domain tag (Decided).**
Content hashes are plain SHA-256 of the canonical bytes, so anyone can verify a prompt file with `sha256sum` after normalizing it. Domain separation is needed only for tree nodes.

**D-08: Hashing is schema-independent (Decided).**
The generic rules (artifact folding, null removal, string arrays as sets, NFC, JCS) apply to any spec. Older implementations can hash newer minor versions and extension types. The cost is that "string array = set" is global: ordered string lists must be arrays of objects. Stop sequences and similar lists are genuinely unordered, and fallback chains belong in separate components anyway.

**D-09: No default injection (Decided).**
Omitted optional members and explicit defaults hash differently. Injecting defaults would tie hashing to a specific schema version (contradicting D-08) and is a classic source of cross-implementation divergence. Producers are expected to emit fields consistently.

**D-10: Hosted models are declared references; behavioural fingerprints are hashed if present (Decided).**
Being honest about what cannot be verified is a design principle. `behavioral_fingerprint` is hashed because its purpose is to surface silent provider drift. If results are noisy, the probe method must make them stable; that is out of scope.

**D-11: Tool privilege model on three axes, following OWASP "excessive agency" (Decided).**
The three axes are functionality (`side_effect`), permissions (`data_access`, `auth_scopes`, `principal`, `limits`) and autonomy (`approval`, plus the separate `autonomy_policy`). `side_effect`, `data_access` and `approval` are REQUIRED: the honest answer "none" must be stated, never implied. `principal` was added for OWASP ASI03 (identity and privilege abuse).

**D-12: Classification as level plus categories (Decided).**
The brief lists "public, internal, confidential, personal data". Personal data is orthogonal to confidentiality (confidential non-personal data exists, and so does public personal data), so the model is an ordered level plus a set of categories. Escalation is a level raised *or* a category added.

**D-13: Diffs produce facets; policies match facets (Decided).**
The diff engine is the only place that understands component semantics. Policies stay pure data: glob patterns over facet names and paths. The facet vocabulary is normative (SPEC §6.3), so policies are portable between implementations.

**D-14: Highest matching rule wins, independent of rule order (Decided).**
Order-independence makes policies composable: an organization adds stricter rules without reasoning about precedence. The trade-off is that a policy cannot *lower* a facet's tier with a narrower rule while a broader rule still matches. The default policy therefore uses exact facet names (no broad globs), so editing one rule is local.

**D-15: Unknown facets get `default_tier` = 2 in the default policy (Decided).**
Extension changes and unmodelled fields are treated as material by default. This is conservative without forcing Tier 3 on every vendor extension.

**D-16: Opaque (hash-only) changes get the worst plausible tier for their type (Decided).**
If a counterparty hides a tool's content, the consumer cannot rule out privilege escalation, so the tier is 3. Prompts and static context max out at Tier 1, so their opaque changes are Tier 1. This makes the cost of non-disclosure explicit and gives publishers an incentive to disclose privileges (content-redacted) rather than whole components.

**D-17: Agent-level capability envelope (Decided).**
Per-tool facets report a newly *added* tool only as `tool.added` (Tier 2). That would under-classify adding an `irreversible` tool to a read-only agent. The diff therefore also compares the agent's maximum side-effect class and data classification, and escalation is Tier 3.

**D-18: Direction-unknown changes to controls are reported as `.modified` (Decided).**
For approval thresholds in another currency, escalation-rule text and guardrail policy documents, the default policy treats `.modified` like `.weakened`. Being conservative is right for controls.

**D-19: Default tier choices beyond the brief (Provisional).**
The brief fixes the main examples; these finer calls are mine and are easy to change in `policies/default.json`:

- orchestration **logic** revision with the same pattern → Tier 1 (privileges are captured on tools, so code changes alone cannot escalate them; pattern change → Tier 2);
- **model endpoint/region** change → Tier 1;
- `runtime.region_changed` → Tier 1 (data residency), other runtime changes → Tier 0;
- **embedding/reranker model swap** (`retrieval.model_ref_changed`) → Tier 2;
- **memory scope widened** (e.g. per-user → tenant) → Tier 3 (cross-user data exposure); other memory growth → Tier 2;
- **tool removed** → Tier 1; **guardrail modified** (direction unknown) → Tier 2;
- **`tool.principal_changed`** → Tier 3;
- **data-source classification raised** → Tier 3 (treated like a privilege escalation).

**D-20: Sub-agent cycles via declared `back_reference` (Decided).**
Hash links cannot form cycles. Back edges are expressed as declared identifiers of an ancestor. Shared sub-agents simply reuse the same root hash.

**D-21: Salt for low-entropy hash-only components via the `amf.salt` extension (Decided).**
A hash-only tool spec can be brute-forced from its small enum space. A salt in `extensions` uses the existing hashing rules, with no special case. It must stay stable across versions to avoid spurious diffs.

**D-22: `classify` exit code (Decided).**
`amf classify` exits 0 by default. `--fail-at N` exits 3 when the tier is ≥ N, for CI gates. A tier-as-exit-code default would turn every Tier-1 change into a "failure".

**D-23: Schemas are strict (`additionalProperties: false`) inside core specs (Decided).**
Strict schemas catch typos such as `temprature`, which would otherwise silently change hashes. Vendor fields go in `extensions`. Model `parameters`, retrieval `parameters` and `chunking`, and `metadata` stay open, because they vary by provider or organization.

**D-24: No product branding (Decided).**
The spec, schemas, code and examples use only `example.com` / `example-model-provider`-style names.
