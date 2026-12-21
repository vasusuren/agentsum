# Prior art

Research done in November 2026 via web search. Several primary sites (opentelemetry.io, aos.owasp.org) could not be fetched from the research environment, so some points rely on secondary sources. Those are marked *(secondary)*. Please verify them against the primary documents before publication.

## Bottom line

**No existing standard covers the core of this spec**: per-component content hashing, a Merkle root over agent components, directional (privilege-aware) diffs, and data-driven change tiers. Several standards cover adjacent ground:

- **inventory** of AI components: CycloneDX ML-BOM, SPDX 3.0 AI, OWASP AgBOM;
- **portable agent definitions**: Oracle Open Agent Spec, AAIF;
- **discovery and identity**: A2A Agent Cards, agent-manifest.org;
- **runtime telemetry**: OpenTelemetry GenAI;
- **signing**: Sigstore, in-toto, OpenSSF Model Signing.

The recommendation is therefore **not** to fork or replace any of these. Instead, keep this spec small and focused on *fingerprinting and change classification*, and provide mappings: export to CycloneDX/AgBOM, OTel attributes for run linkage, in-toto/Sigstore for signatures. The one standard to watch most closely is the **OWASP AOS AgBOM**. It is the nearest neighbour and could become a natural home for these ideas (see §3).

## 1. OpenTelemetry GenAI semantic conventions

- **Covers:** spans for model calls, `invoke_agent` / `create_agent` agent spans and `execute_tool` tool spans. Attributes include `gen_ai.agent.id`, `gen_ai.agent.name`, `gen_ai.agent.description`, `gen_ai.agent.version`, `gen_ai.tool.name`, `gen_ai.tool.type`, `gen_ai.tool.call.id` and `gen_ai.data_source.id` *(secondary)*. Still in **Development** status. In mid-2026 the GenAI and MCP conventions moved to a separate `semantic-conventions-genai` repository to iterate faster *(secondary)*.
- **Lacks:** any notion of an agent's composition or a verifiable configuration identity. `gen_ai.agent.version` is a free-form label, not a content-derived identifier.
- **Relation:** **align and extend.** SPEC §10.1 proposes `gen_ai.agent.manifest.*` and `gen_ai.agent.component.*` attributes in the same style, as a candidate upstream contribution once v0.1 is stable.

## 2. CycloneDX ML-BOM / AI-BOM

- **Covers:** CycloneDX 1.7 (released October 2025, also ECMA-424 2nd ed.) supports ML-BOM: model components with model cards, datasets as data components, and services. The OWASP AI/ML-BOM guide (2026) describes datasets, lineage and repositories. External tools and endpoints can be modelled as `services`, which is the main native hook for agent tooling *(secondary)*.
- **Lacks:** first-class agent concepts: prompts as versioned components, tool **privileges** (side-effect class, approval, spend limits), autonomy policies, guardrails, memory, and sub-agent recursion. Community proposals add these as custom `properties` (e.g. MCP transport) *(secondary)*. It has no Merkle root over the agent and no change-tier semantics. BOM hashes are per-artifact, not a composition fingerprint.
- **Relation:** **reference and map.** A manifest component maps cleanly onto CycloneDX components and services. A future `agentsum export --cyclonedx` would emit an ML-BOM carrying the AgentSum root and leaf hashes as properties. AgentSum should not re-specify model cards or dataset descriptions.

## 3. OWASP Agent Observability Standard (AOS): AgBOM, and the Agent Control Standard (ACS)

- **Covers:** AOS defines an **Agent Bill of Materials (AgBOM)**, a structured inventory of an agent's tools, models, capabilities and dependencies. It deliberately extends existing BOM formats (CycloneDX working draft; SPDX and SWID "help wanted") *(secondary)*. The separate **Agent Control Standard** (2026, listed as an OWASP GenAI resource) has an ACS-Inspect profile that emits an `agbom/snapshot` per session and `agbom/changed` events when components are hot-swapped. It can serialize the AgBOM to CycloneDX 1.6, SPDX 3.0 or SWID. ACS also keeps a rolling SHA-256 chain over session events *(secondary)*.
- **Lacks (as far as could be determined):** a canonicalization and Merkle scheme giving each component a stable hash and the agent a root hash; directional privilege diffs; a policy format for change tiers; hash-only (private) publication with reveal-and-recompute.
- **Relation:** **closest neighbour. Align, and consider proposing upstream.** AgentSum can be read as "the hashing, diff and tier layer an AgBOM lacks". Concretely: (a) AgentSum component types should stay mappable to AgBOM entries; (b) an ACS `agbom/changed` event could carry the AgentSum diff and tier; (c) once v0.1 is reviewed, it is worth contacting the AOS/ACS maintainers about contributing the hashing and tier model. **Flag for Vasu:** decide whether to publish standalone first or engage AOS early (see Q-05 in DECISIONS.md).

## 4. SPDX 3.0 AI and Dataset profiles

- **Covers:** SPDX 3.0 (April 2024) AI profile (`AIPackage`: provenance, architecture, training, limitations, `autonomyType`) and Dataset profile (collection, preprocessing, bias, personal-information flags). The profile-based architecture is designed for domain extensions.
- **Lacks:** agent composition (tools, prompts, privileges, orchestration). No agent-specific profile was found.
- **Relation:** **reference.** `data_source` and `model` components can point to SPDX documents through declared references or content hashes. AgentSum's classification categories (e.g. `personal`) align conceptually with SPDX dataset personal-information fields.

## 5. Model Context Protocol (MCP)

- **Covers:** tool metadata (`name`, `description`, `inputSchema`, optional `outputSchema`) and tool **annotations** as behavioural *hints*: `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`, plus title. Spec revisions are dated (e.g. 2025-03-26, 2025-11-25). The MCP Registry `server.json` describes server name, version and packages *(secondary)*.
- **Lacks:** hints are explicitly untrusted and coarse. There is no spend limit, approval requirement, data classification or auth-scope model, and no hashing of a server's tool set.
- **Relation:** **reuse and map.** `tool_provider` (kind `mcp_server`) mirrors server identity and version. `tool.interface` takes MCP's description and schemas verbatim (content-hashed), so a change to an MCP tool description is caught. A mapping note: `readOnlyHint: true` → `side_effect` ≤ `read`; `destructiveHint: true` → ≥ `write_external` or `irreversible`, to be confirmed by the publisher. AgentSum privileges are *declarations by the deployer*, not hints from the server.

## 6. AIUC-1 (AI agent certification / underwriting standard)

- **Covers:** controls across security, safety, reliability, accountability, data and privacy, and societal risk for AI agents. Certification uses independent audits with **quarterly** technical re-testing and **annual** re-certification. The standard itself is revised quarterly (e.g. the Q3-2026 revision added scoping guidance on which systems a certificate covers, and re-certification procedures) *(secondary)*.
- **Lacks:** no public source found that defines which agent changes (model swap, new tool, prompt edit) require out-of-cycle re-assessment, and no machine-readable definition of "the certified agent".
- **Relation:** **complementary.** An AgentSum root hash is a precise answer to "which agent was certified". The tier classification answers "does this change take it outside the certified scope". The default tiers are a starting point for mapping to an auditor's re-test triggers. This should be discussed with AIUC or an accredited auditor before claiming alignment.

## 7. ISO/IEC 42001 (AI management systems)

- **Covers:** management-system requirements with Annex A controls. Relevant are the A.6 AI system life cycle (requirements, design, verification, deployment, operation and monitoring, technical documentation, event logs) and resource documentation for AI systems (data, tooling, system and computing resources) *(secondary; control numbering varies between summaries)*.
- **Lacks:** it is a management standard, not a technical format.
- **Relation:** **supports evidence.** A manifest is a machine-readable artifact for the system documentation and resource-inventory controls. Diffs and tiers support documented change management. Run linkage (§10.1) supports event logging. No format alignment is needed.

## 8. EU AI Act, Annex IV technical documentation

- **Covers:** for high-risk AI systems: a general description (including versions of relevant software or firmware and how the system interacts with other software), detailed design elements, data requirements, monitoring, a description of changes made through the lifecycle, and the standards applied. Documentation must be kept up to date (Art. 11).
- **Lacks:** no format. "Substantial modification" (Art. 3(23), Art. 43(4)) triggers new conformity assessment, but is not defined at component level.
- **Relation:** **supports evidence.** Manifest versions with signed roots form a precise change history for the lifecycle-changes section. Tier classification can feed, but must not replace, a provider's legal assessment of substantial modification. The spec deliberately does not equate any tier with a legal category.

## 9. Sigstore, in-toto, OpenSSF Model Signing

- **Covers:** in-toto Attestation v1 (Statement: subject digests plus a typed predicate; custom predicate types are URIs). DSSE envelopes. Sigstore keyless signing with transparency logs. **OpenSSF Model Signing (OMS)**, formalized in 2025, wraps in-toto statements in Sigstore bundles for model artifacts, is adopted by major model hubs, and has stated plans to extend chain of custody to datasets and agent workflows.
- **Lacks:** a definition of *what* an agent's identity is. These standards sign digests of artifacts.
- **Relation:** **reuse, do not invent.** SPEC §10.2 signs manifests and run records as in-toto statements in Sigstore bundles. Model weights signed with OMS are referenced by digest. If OMS extends to agent workflows, AgentSum's root hash is a candidate subject digest. This is worth raising with the OpenSSF AI/ML working group.

## 10. OWASP Top 10 for Agentic Applications (ASI, December 2025)

- **Covers:** agentic risks including tool misuse (ASI02) and identity and privilege abuse (ASI03). It introduces the principle of **least agency**: grant only the autonomy a task needs. Recommended controls include least-agency tool scoping, parameter validation, per-agent identities and short-lived scoped credentials. Excessive agency (from the LLM Top 10) is the root concept: excessive functionality, permissions and autonomy.
- **Relation:** **informs the privilege model.** AgentSum's three axes map directly: **functionality** (which tools, `side_effect`), **permissions** (`data_access`, `auth_scopes`, `principal`, `limits`) and **autonomy** (`approval`, `autonomy_policy`). `principal` was added specifically for ASI03 (acting as the end user vs. a service identity). Privilege escalation on any axis defaults to Tier 3.

## 11. Agent cards and agent metadata formats

| Format | What it is | Overlap | Relation |
|---|---|---|---|
| **A2A Agent Card** (A2A v1.0, 2026) | Discovery document: name, description, endpoint, capabilities, skills, auth schemes. Optional detached **JWS signatures** over the RFC 8785-canonicalized card *(secondary)*. | Identity and skills; uses JCS like AgentSum. | **Complementary.** A card says how to *talk to* an agent; a manifest says what it *is*. A card can carry the AgentSum root hash in an extension, letting a caller check which configuration it is talking to. |
| **agent-manifest.org "Agent Manifest" v1.0** (single author, CC-BY-4.0, Zenodo DOI) | Pre-execution declaration of agent identity, authority and boundaries. | Name collision; some overlap in declaring boundaries. | No hashing, diff or tiers found. Name conflict avoided by naming this spec AgentSum (Q-01). |
| **Oracle Open Agent Specification** (Agent Spec, 2025–26) | Framework-agnostic declarative language for agents and flows, with tool types (incl. MCP), runtimes and adapters, and a Python SDK. | Describes agents, tools and flows. | **Complementary.** Agent Spec is a portable *definition* to *run*; AgentSum is a *fingerprint* to *govern*. An Agent Spec document can be the content-hashed `orchestration.logic`, and an adapter could derive a manifest from it. |
| **AAIF** (IETF individual draft, 2026) | Portable definition of AI agents across frameworks. | Like Agent Spec. | Same relation as Agent Spec. Early stage. |
| **IntentWeb AgentManifest** (IETF individual draft) | Website-side `/.well-known/agent.json` telling agents what a site allows. | Name only. | Unrelated. |
| **ABOM / abom-cli**, **ai-agentbom** (open-source tools) | A signed "composition manifest" with a JSON schema and hash-chained action records (abom-cli); a static AgBOM scanner (ai-agentbom). | Closest *tooling* analogues. | Implementations, not standards. Their existence confirms demand. AgentSum's contribution is the normative hashing, diff and tier semantics. |

## Sources

- OpenTelemetry GenAI agent spans: https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-agent-spans ; Dash0 explainer (Sept 2026): https://www.dash0.com/knowledge/opentelemetry-genai-semantic-conventions-explained
- CycloneDX specification: https://github.com/CycloneDX/specification/ ; ECMA-424: https://ecma-international.org/publications-and-standards/standards/ecma-424/ ; OWASP AI/ML-BOM guide summary: https://www.aigl.blog/owasp-authoritative-guide-to-ai-ml-bom/ ; NIST BOM ecosystem talk (May 2026): https://csrc.nist.gov/csrc/media/Presentations/2026/the-evolving-bom-ecosystem/20260519-Crossley-BOM-Ecosystem.pdf
- OWASP AOS AgBOM: https://aos.owasp.org/spec/inspect/ ; Agent Control Standard: https://genai.owasp.org/resource/agent-control-standard/ , https://github.com/ashayraut/ACS
- SPDX 3.0 model: https://github.com/spdx/spdx-3-model ; AI-BOM with SPDX 3.0 paper: https://arxiv.org/pdf/2510.07070
- MCP tool annotations (secondary): https://www.mcpbundles.com/guides/tool-annotations
- AIUC-1: https://drata.com/updates/aiuc-1-version-update-july-2026 ; https://labs.cloudsecurityalliance.org/research/csa-research-note-aiuc1-agentic-ai-security-standard-q2-2026/
- ISO/IEC 42001 Annex A (secondary): https://isms.online/iso-42001/annex-a-controls
- EU AI Act Annex IV: https://artificialintelligenceact.eu/annex/4/ ; https://ai-act-service-desk.ec.europa.eu/en/ai-act/annex-4
- in-toto predicates: https://github.com/in-toto/attestation/blob/v1.0.2/spec/predicates ; OpenSSF Model Signing: https://openssf.org/?p=8454
- OWASP Top 10 for Agentic Applications: https://genai.owasp.org (primary); summaries https://cycode.com/blog/owasp-top-10-agentic-applications/ , https://neuraltrust.ai/blog/owasp-top-10-for-agentic-applications-2026
- A2A agent cards (secondary): https://pub.towardsai.net/before-your-agent-trusts-a-stranger-how-a2a-v1-0-signs-agent-cards-aa92c6c7e84b
- agent-manifest.org: https://github.com/agent-manifest
- Oracle Open Agent Specification: https://github.com/oracle/agent-spec ; https://arxiv.org/abs/2510.04173
- AAIF draft: https://ftp.sparcs.org/ietf/draft-schemacommons-aaif-00.html ; IntentWeb draft: https://ftp.sjtu.edu.cn/pub/internet-drafts/draft-jernalczyk-intentweb-agent-manifest-00.html
- abom-cli: https://pypi.org/project/abom-cli/ ; ai-agentbom: https://pypi.org/project/ai-agentbom/
- RFC 8785 Python implementation (not used; JCS implemented in-house): https://pypi.org/project/rfc8785
