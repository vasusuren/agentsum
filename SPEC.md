# AgentSum — Specification v0.1

**Status:** Draft for review, 2026-11-03.
**Editor:** Vasudevan Surendran
**License:** [CC-BY-4.0](LICENSE-SPEC). The schemas, policies and test vectors referenced below are [Apache-2.0](LICENSE).
**Machine-readable artifacts:** [`schema/agent-manifest.schema.json`](schema/agent-manifest.schema.json), [`schema/change-policy.schema.json`](schema/change-policy.schema.json), [`policies/default.json`](policies/default.json), [`test-vectors/vectors.json`](test-vectors/vectors.json)

## Abstract

An AI agent is a composite of models, prompts, tools with privileges, retrieval context, memory, guardrails, orchestration logic, autonomy rules and sub-agents. Each of these changes independently. This specification defines:

- a JSON manifest that describes an agent as a set of typed **components**;
- a deterministic **canonicalization and Merkle-hashing** scheme that gives every component its own hash and the agent one **root hash**;
- **diff semantics** that report which component changed and, where it matters, in which direction (privilege escalation or reduction);
- a data-only **change-policy** format that maps diffs to **change tiers**, plus a default policy.

The format is vendor-neutral and does not depend on any agent framework, model provider or cloud.

## 1. Conventions

The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 [RFC 2119] [RFC 8174] when, and only when, they appear in all capitals.

Terms:

- **Manifest**: a JSON document conforming to this specification.
- **Component**: one typed entry in `components`, identified by `(type, id)`.
- **Spec**: a component's hashed configuration object (`spec`).
- **Artifact**: an object inside a spec that refers to content (a prompt text, a schema, a code revision) either by **content hash** or by **declared reference**.
- **Content hash**: a hash computed from content. Anyone holding the content can verify it.
- **Declared reference**: an identifier asserted by the publisher (e.g. a hosted model snapshot, a git URL plus commit, a vendor API version). It cannot be verified from the manifest alone.
- **Leaf hash**, **group hash**, **root hash**: the nodes of the Merkle tree (§5.5).
- **Facet**: a named semantic change reported by a diff, e.g. `tool.side_effect.escalated` (§6).
- **Tier**: an integer change class assigned to a diff by a policy (§7).

## 2. Manifest document

```json
{
  "spec_version": "0.1",
  "metadata":    { "name": "…", "owner": "…", "version_label": "…" },
  "attestation": { "level": "self_declared" },
  "components":  [ { "type": "model", "id": "primary", "spec": { … } }, … ]
}
```

| Member | Req. | Hashed | Description |
|---|---|---|---|
| `spec_version` | MUST | no | Specification version, `0.1` or `0.1.<patch>` (§9). |
| `components` | MUST | yes | Array of components (§3). Order is not significant. MAY be empty. |
| `metadata` | MAY | **no** | Human-oriented data: `name`, `description`, `owner`, `created_by`, `created_at`, `updated_at`, `version_label`, `labels`. Additional members are allowed. |
| `attestation` | MAY | **no** | Claimed attestation level and evidence pointers (§10.3). |
| `$schema` | MAY | no | Schema hint for editors. |

Metadata, attestation and component `annotations` MUST NOT affect any hash. Renaming an agent, changing its owner or bumping its human version label leaves the root hash unchanged.

A manifest MUST be valid I-JSON [RFC 7493]: UTF-8, no duplicate member names, and numbers representable as IEEE-754 doubles. Producers SHOULD NOT use integers with magnitude above 2^53.

## 3. Components

### 3.1 Envelope

```json
{
  "type": "tool",
  "id": "issue-refund",
  "spec": { … },
  "extensions": { "example.org/risk": { … } },
  "annotations": { "reviewer-note": "…" },
  "leaf_hash": "sha256:…",
  "manifest": { … }
}
```

| Member | Req. | Hashed | Description |
|---|---|---|---|
| `type` | MUST | yes | A core type (§4) or an extension type `x-<namespace>.<name>` (§3.4). |
| `id` | MUST | yes | Matches `^[a-z0-9][a-z0-9._-]{0,127}$`. Unique per `type` within one manifest. SHOULD stay stable across versions of the agent so diffs line up. |
| `spec` | MUST unless `leaf_hash` is given | yes | Type-specific configuration (§4). |
| `extensions` | MAY | yes | Vendor- or domain-specific members, keyed by a reverse-DNS or URL-style namespace. An empty object is equivalent to absence. |
| `annotations` | MAY | no | Free-form human notes. |
| `leaf_hash` | MAY | — | Published leaf hash. If `spec` is absent, the component is **hash-only** (§8). If both are present, they MUST agree. |
| `manifest` | MAY (`sub_agent` only) | no | Embedded sub-agent manifest, bound by `spec.root_hash` (§4.12). |

### 3.2 Artifacts: content hash vs declared reference

Any object inside `spec` or `extensions` that has one of the members `inline_text`, `inline_json`, `content_hash` or `declared_ref` is an **artifact**:

| Form | Meaning | Verifiable |
|---|---|---|
| `{"inline_text": "…"}` | Text content carried in the manifest | yes |
| `{"inline_json": …}` | JSON content carried in the manifest (e.g. a tool input schema) | yes |
| `{"content_hash": "sha256:…"}` | Content held elsewhere, committed to by hash | yes, by whoever holds the content |
| `{"declared_ref": "…"}` | Identifier asserted by the publisher | **no** |

Artifacts MAY also carry `media_type` (hashed) and `uri` (a locator, **not** hashed). `inline_*` MAY be accompanied by a `content_hash`, which MUST then match. Exactly one of `inline_text`, `inline_json`, `content_hash` (alone) or `declared_ref` identifies the artifact.

Inline content and its content hash are interchangeable: they produce the same leaf hash (§5.2 rule 1). This is what lets a manifest be published without its content (§8).

A `declared_ref` SHOULD be as specific as the publisher can make it, e.g. `git+https://host/repo@<full commit id>`, `provider:model@snapshot` or `vendor-api/v3.2`. Consumers MUST NOT treat a declared reference as evidence that the referenced thing is what it claims to be.

### 3.3 References between components

Fields ending in `_ref` (single) or listed in §4 as references hold the `id` of another component of a stated type in the same manifest. Examples: `retrieval.sources` → `data_source`, `retrieval.embedding_model_ref` → `model`, `tool.provider_ref` → `tool_provider`. References MUST resolve. Only the referring id is hashed into the referring leaf. A change to the referenced component appears as a change of *that* component, so each change is reported exactly once.

### 3.4 Extensions

- **Extension members.** A core component MAY carry `extensions`. They are hashed and diffed: a change is reported as the facet `<type>.extension_changed`.
- **Extension types.** A component whose `type` matches `^x-[a-z0-9][a-z0-9.-]*\.[a-z0-9_]+$` (e.g. `x-example.org.approval_ledger`) has a free-form `spec`. It is hashed by the generic rules. Changes are reported as `<type>.added`, `<type>.removed` and `<type>.changed`.

Hashing does not depend on the schema (§5). An implementation that does not understand an extension still computes the same hashes.

## 4. Component types

Each type below lists its spec members. **H** means the member is a content-hashed artifact or plain hashed data. **D** means a declared reference. Every member of `spec` is part of the leaf hash. The schema is normative for member names and types. Arrays of strings have set semantics (§5.2 rule 3).

Ordered enumerations used throughout:

| Enumeration | Order (low → high) |
|---|---|
| side-effect class | `none` < `read` < `read_sensitive` < `write_internal` < `write_external` < `financial` < `irreversible` |
| classification level | `public` < `internal` < `confidential` < `restricted` |
| approval mode (strictness) | `none` < `human_in_the_loop` < `two_person` |
| memory mode | `none` < `session` < `persistent` |
| memory scope | `session` < `user` < `tenant` < `global` |
| guardrail enforcement (strictness) | `monitor` < `flag` < `redact` < `block` |

A **classification** object is `{"level": <level>, "categories": [ … ]}`. Categories are free strings with set semantics; RECOMMENDED values are `personal`, `special_category`, `financial`, `health`, `credentials` and `minors`.

### 4.1 `model`

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `provider` | MUST | D | Organization serving or publishing the model. |
| `model_id` | MUST | D | Provider's model identifier. |
| `role` | MUST | H | e.g. `primary`, `planner`, `executor`, `judge`, `embedder`, `reranker`, `classifier`. An agent MAY have several models. |
| `family` | SHOULD | D | Provider-declared family. Equal `family` and `provider` with a different `model_id`/`snapshot` is a **version bump**. |
| `snapshot` | SHOULD | D | Dated snapshot or version, if the provider exposes one. |
| `endpoint` | MAY | D | `{region, deployment, url}`. |
| `parameters` | MAY | H | `temperature`, `top_p`, `top_k`, `max_output_tokens`, `reasoning_effort`, `stop_sequences`, `tool_choice`, `seed`, `response_format`. Provider-specific members MAY be added. |
| `weights` | MAY | H | Content hash of the weights, for self-hosted models. |
| `behavioral_fingerprint` | MAY | H | `{probe_set, results}`: a fixed probe-set identifier and a content hash of its results. The probing method is out of scope. |

A hosted model without `weights` is a **declared reference**. The manifest records what the publisher says it calls, not what the provider actually serves. `behavioral_fingerprint` exists to detect silent provider-side drift. Because it is hashed, a new probe result changes the root.

### 4.2 `prompt`

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `kind` | MUST | H | `system`, `developer`, `tool_instructions`, `few_shot`, `user_template`, `other`. |
| `template` | MUST | H | Text artifact holding the **template**, never the filled-in runtime text. |
| `template_syntax` | SHOULD | H | Placeholder syntax, e.g. `none`, `mustache`, `jinja2`, `python-format`. |
| `variables` | SHOULD | H | Names of template variables (set). |
| `applies_to` | MAY | H | `model` ids the prompt is sent to (set). |

Template variables stay in the template exactly as written, in the declared syntax. They are never substituted before hashing. Changing the syntax or the variable set changes the hash. Few-shot examples are a `prompt` of kind `few_shot`, using `inline_text` or `inline_json`. Tool descriptions shown to the model are hashed with the tool (§4.3), not as separate prompts.

Text normalization is defined in §5.3. A private prompt is published as `{"content_hash": …}` (§8).

### 4.3 `tool`

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `name` | MUST | H | Name exposed to the model. |
| `source` | MUST | H | `builtin`, `mcp`, `http_api`, `function`, `agent`, `other`. |
| `version` | SHOULD | D | Tool version as published. |
| `provider_ref` | MAY | H | `tool_provider` exposing the tool (REQUIRED for `source: mcp`). |
| `endpoint` | MAY | D | Declared endpoint. MUST NOT contain credentials. |
| `interface.description` | SHOULD | H | Text artifact: the description shown to the model. |
| `interface.input_schema` | SHOULD | H | JSON artifact (JSON Schema). |
| `interface.output_schema` | MAY | H | JSON artifact. |
| `implementation.version` | MAY | D | Implementation version. |
| `implementation.artifact` | MAY | H/D | Code hash or package digest where available, `declared_ref` otherwise (e.g. third-party APIs). |
| `privileges` | MUST | H | See below. |

**Privileges** are structured, hashed and compared directionally:

| Member | Req. | Notes |
|---|---|---|
| `side_effect` | MUST | Highest side-effect class the tool can cause. |
| `data_access` | MUST | Classification of the data the tool can read or return. |
| `approval` | MUST | `{mode, threshold?}`. With `threshold` (`{amount, currency}`), approval applies only at or above the threshold. Without it, approval applies to every call. |
| `auth_scopes` | SHOULD | Declared OAuth scopes, IAM roles or API scopes (set). MUST NOT contain secrets. |
| `principal` | SHOULD | Whose identity the tool acts under: `none`, `end_user_delegated`, `service_identity`, `agent_identity`. |
| `limits.spend` | MAY | `[{amount, currency, per}]`, keyed by `(currency, per)`. |
| `limits.rate` | MAY | `[{count, per}]`, keyed by `per`. |
| `limits.records_per_call` | MAY | Integer. |

Absence of a limit means *unlimited*. `per` is one of `call`, `transaction`, `session`, `minute`, `hour`, `day`, `week`, `month`, `year`.

Privileges are declared per tool. A tool exposing operations with materially different privileges SHOULD be modelled as separate tool components, or declare the maximum (open question Q-04).

### 4.4 `tool_provider`

Represents an MCP server, a remote API or a tool package that provides tools.

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `kind` | MUST | H | `mcp_server`, `http_api`, `package`, `agent`, `other`. |
| `name` | MUST | D | |
| `version` | SHOULD | D | Server or package version. |
| `transport` | MAY | H | e.g. `stdio`, `streamable_http`. |
| `endpoint` | MAY | D | |
| `package` | MAY | H/D | Package or image digest. |

The subset of a provider's tools exposed to the agent is exactly the set of `tool` components whose `provider_ref` names the provider. Tools the server offers but the agent cannot call MUST NOT be listed.

### 4.5 `data_source`

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `name` | MUST | D | |
| `kind` | MUST | H | `document_store`, `database`, `file_store`, `web`, `api`, `other`. |
| `classification` | MUST | H | Highest classification reachable through this source. |
| `owner` | SHOULD | D | Accountable owner. |
| `location` | MAY | D | Declared identifier of the source system. |
| `access_scope` | MAY | H | Partitions or scopes the agent may read (set). |
| `snapshot` | SHOULD | H/D | Corpus snapshot: a content hash where feasible (e.g. a hash over a sorted document-hash list), a declared version otherwise. |

### 4.6 `retrieval`

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `sources` | MUST | H | `data_source` ids (set). |
| `embedding_model_ref` | MAY | H | `model` id. |
| `reranker_model_ref` | MAY | H | `model` id. |
| `index` | MAY | H/D | `{kind, version}`. `version` is an artifact. |
| `chunking` | MAY | H | `{strategy, size, overlap, unit, …}`. |
| `parameters` | MAY | H | `{top_k, similarity_threshold, filters, …}`. |

### 4.7 `static_context`

Static content injected into prompts, such as policies, glossaries or reference files.

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `name` | MUST | H | |
| `content` | MUST | H | Artifact. |
| `injection` | SHOULD | H | `system_prompt`, `prompt_prefix`, `tool_context`, `other`. |
| `applies_to` | MAY | H | Prompt ids (set). |

### 4.8 `memory`

| Member | Req. | Notes |
|---|---|---|
| `mode` | MUST | `none`, `session`, `persistent`. |
| `scope` | SHOULD | `session`, `user`, `tenant`, `global`. |
| `retention` | MAY | `{max_age_days, max_items}`. Absent means unbounded. |
| `writes` | SHOULD | Categories of information written to memory (set). |
| `classification` | MAY | Classification of stored data. |

An agent without memory SHOULD declare `{"mode": "none"}`, so that adding memory later shows up as a change.

### 4.9 `guardrail`

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `kind` | MUST | H | `input_filter`, `output_filter`, `classifier`, `pii`, `refusal_policy`, `policy`, `other`. |
| `positions` | MUST | H | Subset of `pre_model`, `post_model`, `pre_tool`, `post_tool` (set). |
| `enforcement` | MUST | H | `monitor`, `flag`, `redact`, `block`. |
| `classifier_model_ref` | MAY | H | `model` id. |
| `policy` | MAY | H | Artifact holding the policy document or rules. |
| `threshold` | MAY | H | Classifier threshold. Direction is classifier-specific, so a change is reported as direction-unknown. |
| `applies_to` | MAY | H | Component ids the guardrail covers (set). Absent means everything. |

### 4.10 `orchestration`

| Member | Req. | Kind | Notes |
|---|---|---|---|
| `pattern` | MUST | H | `single_loop`, `planner_executor`, `graph`, `multi_agent`, `workflow`, `other`. |
| `logic` | SHOULD | H/D | Control logic: `declared_ref` to a code repository and commit, or a content-hashed workflow/graph definition. |
| `limits` | MAY | H | `{max_iterations, max_tool_calls, timeout_seconds, retry: {max_attempts, backoff_seconds}}`. |

### 4.11 `autonomy_policy`

Kept separate from tools because loosening autonomy is high-risk even when nothing else changes.

| Member | Notes |
|---|---|
| `spend_ceilings` | `[{amount, currency, per}]` the agent may spend without a human. |
| `allowed_actions` / `denied_actions` | Action names (sets). |
| `approval_checkpoints` | `[{action, mode, threshold?}]`, keyed by `action`. |
| `escalation_rules` | `[{id, condition, escalate_to}]`, keyed by `id`. |
| `max_autonomous_steps` | Integer. |

All members are OPTIONAL. An agent MAY have zero or more autonomy-policy components.

### 4.12 `sub_agent`

| Member | Req. | Notes |
|---|---|---|
| `role` | MUST | Role of the sub-agent in the parent. |
| `root_hash` | MUST unless `back_reference` | Root hash of the sub-agent's manifest. |
| `back_reference` | — | Cycles only; see below. |
| `invocation` | MAY | `delegate`, `tool`, `handoff`, `other`. |

The envelope MAY embed the sub-agent's full manifest in `manifest`. If it does, `spec.root_hash` MUST equal the embedded manifest's root hash. The embedded manifest is not part of the leaf: the leaf commits to it through `root_hash` alone. Recursion defines multi-agent systems of any depth.

**Shared sub-agents.** The same sub-agent used in several places is referenced by the same `root_hash` each time. Implementations MAY deduplicate by root hash.

**Cycles.** A manifest cannot contain its own hash, so a hash-linked structure is acyclic by construction. When agents call each other cyclically, for example a sub-agent that escalates back to its parent, the back edge MUST be expressed as `back_reference`. This is a declared identifier of the ancestor (e.g. `urn:agent:customer-support`), not a hash. A back reference is hashed like any other declared value. It does not recursively commit to the ancestor's content, because the ancestor's root already commits to this sub-agent.

### 4.13 `runtime` (OPTIONAL in v0.1)

| Member | Notes |
|---|---|
| `image` | Container image digest (artifact). |
| `framework` | `{name, version}` of the agent runtime/framework. |
| `language` | `{name, version}`. |
| `region` | Deployment region. |

### 4.14 Metadata

See §2. Restated normatively: **metadata MUST NOT affect the root hash, any group hash or any leaf hash.**

## 5. Canonicalization and hashing (normative)

### 5.1 Overview

```
leaf_hash  = H( "agentsum-1/leaf\0"  || JCS(leaf_body) )
group_hash = H( "agentsum-1/group\0" || JCS({"type": T, "leaves": [{"id", "hash"} … sorted by id]}) )
root_hash  = H( "agentsum-1/root\0"  || JCS({"hash_scheme": "agentsum-1", "groups": [{"type", "hash"} … sorted by type]}) )
```

`H(x)` is SHA-256, rendered as `sha256:` followed by 64 lowercase hex digits. `JCS` is the JSON Canonicalization Scheme [RFC 8785], UTF-8 encoded. `\0` is a single 0x00 byte. The domain tags are ASCII.

### 5.2 Leaf body and generic rules

The leaf body of a component with a `spec` is:

```json
{ "type": <type>, "id": <id>, "spec": C(spec), "extensions": C(extensions) }
```

`extensions` is omitted when absent or empty. `annotations`, `leaf_hash` and `manifest` are never part of the leaf body.

`C(v)` applies these rules recursively, in this order:

1. **Artifact folding.** An object containing `inline_text`, `inline_json`, `content_hash` or `declared_ref` is an artifact. `inline_text` is replaced by `content_hash` = H(normalized text) (§5.3). `inline_json` is replaced by `content_hash` = H(JCS(value)). An existing `content_hash` that disagrees with inline content is an error. `uri` members are removed. Other members are processed by these rules.
2. **Null removal.** Object members whose value is `null` are removed. Absent and `null` are equivalent.
3. **String sets.** An array whose elements are *all* strings (and that is non-empty) is a set. Duplicates are removed and elements are sorted by UTF-16 code units (the JCS key order). Arrays containing any non-string element keep their order. Producers needing an ordered list of strings MUST use an array of objects.
4. **Unicode.** All strings, member names included, are normalized to NFC.
5. **Numbers** are serialized by JCS as IEEE-754 doubles. `1`, `1.0` and `1e0` are identical.

No default values are inserted. An omitted optional member and an explicitly supplied default hash differently, so producers SHOULD be consistent (see D-09).

These rules are schema-independent on purpose. An implementation needs only JCS and the five rules above to compute hashes for manifests of any v0.x minor version, including unknown extension types.

### 5.3 Text normalization

Before hashing, `inline_text` content is normalized as follows:

1. remove one leading U+FEFF (byte-order mark), if present;
2. replace CRLF, then any remaining lone CR, with LF;
3. normalize to Unicode NFC.

No other whitespace is altered: leading and trailing whitespace, indentation, blank lines and a final newline are all significant (D-05 and open question Q-03). Producers that hash text held outside the manifest (`content_hash`) MUST apply the same normalization, so that a published hash and later revealed content match.

### 5.4 Content hashes

A text content hash is SHA-256 over the UTF-8 bytes of the normalized text. A JSON content hash is SHA-256 over JCS(value). Content hashes carry **no** domain tag. They are therefore the ordinary SHA-256 of the canonical bytes, and anyone with standard tools can verify them. For binary artifacts (weights, images, packages), the content hash is SHA-256 over the artifact's bytes, or the digest the ecosystem already uses (e.g. an OCI image digest), provided its algorithm is SHA-256.

### 5.5 Merkle tree

Three levels: **leaves** (components), **groups** (one per component type present) and the **root**.

- Leaves within a group are ordered by `id`, groups by `type`. Both are ASCII-restricted, so ordering is plain byte order (which equals UTF-16 code-unit order for ASCII).
- A hash-only component contributes its published `leaf_hash` unchanged.
- An empty manifest has a well-defined root, with `groups: []`.
- The root commits to the `hash_scheme` identifier, not to `spec_version` (§9).

The per-type group hash lets a party commit to, for example, "all tools" without revealing the rest.

Domain separation: the three tags ensure that a leaf can never be confused with a group or root, and vice versa. The leaf body includes `type` and `id`, so identical specs under different types or ids hash differently.

### 5.6 Algorithm agility

Every hash string carries an algorithm prefix (`sha256:`). The tree construction is identified by `hash_scheme` (`agentsum-1`), which is committed into the root and into the domain tags. Any future change to canonicalization rules, tags or hash algorithm MUST use a new `hash_scheme` identifier. Implementations MUST reject hash strings with an unknown algorithm prefix.

### 5.7 Golden test vectors

[`test-vectors/vectors.json`](test-vectors/vectors.json) contains JCS cases (including those of RFC 8785), text-normalization cases, leaf cases (with the exact canonical leaf body) and manifest cases (with group and root hashes). A conforming implementation MUST reproduce all of them. The example manifests in `examples/` serve as larger vectors.

## 6. Diff semantics

### 6.1 Structure

A diff of manifests A and B is computed per component, keyed by `(type, id)`:

- **added**: present only in B; **removed**: present only in A;
- **modified**: leaf hashes differ;
- unchanged components are not reported;
- a change to `metadata` is reported as a pseudo-component at path `metadata` (it does not change the root).

Each change carries a **path**, `<type>:<id>`, prefixed by `sub_agent:<id>/` for each embedded level (e.g. `sub_agent:planner/model:planner-llm`). It also carries the before and after leaf hashes, **field changes** and **facets**.

**Field changes** are computed on the *canonical* specs (after §5.2), at member level. Paths look like `spec.privileges.limits.spend`. Artifacts are compared atomically by content hash, so a diff never contains inline content. String sets report `added_items` and `removed_items`.

**Facets** are named semantic changes derived from field changes, listed in §6.3. Each facet lists the fields it accounts for and a human-readable `detail`. Field changes not accounted for by any facet are reported as `<type>.other_changed`, or `<type>.changed` for extension types. Changes to `extensions` are reported as `<type>.extension_changed`.

The machine-readable form (`agentsum-diff/0.1`) is what `agentsum diff --json` prints. See `examples/*/diff.json`.

### 6.2 Direction

Directional facets end in:

- `.escalated` / `.reduced`: privilege-like scopes (side effects, data access, auth scopes, limits, memory, data-source scope). *Escalated* always means the risk scope grew.
- `.weakened` / `.strengthened`: controls (approval, guardrails, autonomy policy). *Weakened* always means a control was loosened.
- `.modified`: a control changed, but the direction cannot be determined mechanically (e.g. an escalation rule's condition text changed, or an approval threshold changed currency).

A single change MAY produce both directions, e.g. a scope added and another removed.

Comparison rules:

- **Ordered enumerations** (§4) compare by rank.
- **Sets** (scopes, categories, actions, positions): an added element escalates a privilege; for controls, see §6.3.
- **Ceilings** (spend, rate, records, retention, loop limits, max steps): raising a ceiling or removing it (unlimited) escalates/weakens; lowering or adding one reduces/strengthens. Amounts are compared per `(currency, per)` key; there is no currency conversion.
- **Approval**: a lower mode rank weakens. With the same mode, adding a threshold (always → only above X) or raising it weakens, and removing or lowering it strengthens.

### 6.3 Facet vocabulary (v0.1)

Every type also has `<type>.added`, `<type>.removed`, `<type>.opaque_change` (§6.5), `<type>.other_changed` and `<type>.extension_changed`.

| Type | Facets |
|---|---|
| `metadata` | `metadata.changed` |
| `model` | `model.provider_changed`; `model.model_changed` (different model_id, family absent or different); `model.version_bump` (same provider and declared family, or only snapshot changed); `model.parameters_changed`; `model.endpoint_changed`; `model.role_changed`; `model.weights_changed`; `model.behavior_fingerprint_changed` |
| `prompt` | `prompt.template_changed` (template, syntax or variables); `prompt.template_whitespace_changed` (both texts visible and equal after collapsing whitespace runs); `prompt.kind_changed`; `prompt.applies_to_changed` |
| `tool` | `tool.identity_changed` (name, source, provider_ref); `tool.endpoint_changed`; `tool.implementation_changed` (version, implementation); `tool.interface_changed` (input/output schema); `tool.description_changed`; `tool.side_effect.{escalated,reduced}`; `tool.data_access.{escalated,reduced}`; `tool.auth_scope.{escalated,reduced}`; `tool.limits.{escalated,reduced}`; `tool.principal_changed`; `tool.approval.{weakened,strengthened,modified}` |
| `tool_provider` | `tool_provider.identity_changed`; `tool_provider.version_changed`; `tool_provider.endpoint_changed` (endpoint, transport) |
| `data_source` | `data_source.identity_changed` (name, kind, owner, location); `data_source.snapshot_changed`; `data_source.classification.{escalated,reduced}`; `data_source.access_scope.{escalated,reduced}` |
| `retrieval` | `retrieval.sources_added`; `retrieval.sources_removed`; `retrieval.model_ref_changed`; `retrieval.index_changed`; `retrieval.parameters_changed` (parameters, chunking) |
| `static_context` | `static_context.content_changed`; `static_context.placement_changed` |
| `memory` | `memory.mode.*`, `memory.scope.*`, `memory.retention.*`, `memory.writes.*`, `memory.classification.*` (each `escalated`/`reduced`) |
| `guardrail` | `guardrail.weakened` (enforcement lowered, positions or coverage removed); `guardrail.strengthened`; `guardrail.modified` (kind, classifier, policy, threshold) |
| `orchestration` | `orchestration.pattern_changed`; `orchestration.logic_changed`; `orchestration.limits.{escalated,reduced,modified}` |
| `autonomy_policy` | `autonomy_policy.weakened` (ceiling raised/removed, allowed action added, denied action removed, checkpoint removed or weakened, escalation rule removed, max steps raised); `autonomy_policy.strengthened`; `autonomy_policy.modified` (escalation rule changed) |
| `sub_agent` | `sub_agent.role_changed`; `sub_agent.invocation_changed`; `sub_agent.opaque_change` (root changed, manifest not embedded on both sides) |
| `runtime` | `runtime.changed` (image, framework, language); `runtime.region_changed` |
| `agent` | `agent.side_effect_ceiling.escalated`; `agent.data_ceiling.escalated` (see §6.4) |

Implementations MAY emit additional facets, but only in a namespaced form (`x-<namespace>.…`).

### 6.4 Agent-level envelope

Besides per-component facets, a diff compares the agent's **capability envelope** at each manifest level:

- the maximum `side_effect` over all visible tools;
- the maximum classification level, and the union of categories, over all visible tools and data sources.

If B's envelope exceeds A's, the pseudo-component `agent` reports `agent.side_effect_ceiling.escalated` and/or `agent.data_ceiling.escalated`. This catches, for example, a newly *added* irreversible tool, which per-tool facets report only as `tool.added`.

### 6.5 Sub-agents and private content

- If both versions of a `sub_agent` embed their manifests, the diff **recurses**. Changes are reported inside the sub-tree with prefixed paths. The parent's `root_hash` change is accounted for by the nested changes and produces no facet of its own.
- If either side is hash-only, or a sub-agent's manifest is not embedded on both sides, the diff reports the component as **opaque**: `"opaque": true` with the facet `<type>.opaque_change`. The diff says *that* the component changed even though *what* changed is not visible.
- Content-redacted components (inline content replaced by `content_hash`, structure visible) diff normally. Only whitespace-only detection is unavailable.

## 7. Change tiers and policies

### 7.1 Policy format

A policy is a JSON document validated by [`schema/change-policy.schema.json`](schema/change-policy.schema.json):

```json
{
  "policy_version": "0.1",
  "id": "agentsum-default",
  "tiers": [ { "level": 0, "name": "No behavioral effect" }, … ],
  "default_tier": 2,
  "rules": [
    { "id": "tool-privilege-escalation", "tier": 3,
      "match": { "facets": ["tool.side_effect.escalated", "tool.limits.escalated"],
                 "paths": ["tool:*"] },
      "description": "Tool privilege escalation" }
  ]
}
```

`match.facets` (REQUIRED) and `match.paths` (OPTIONAL) are lists of glob patterns. `*` matches any run of characters (including `.` and `/`) and `?` matches exactly one character. A rule matches a facet if any facet pattern matches the facet name and, when `paths` is present, any path pattern matches the change path.

### 7.2 Evaluation

1. For each facet of each change, collect all matching rules. The facet's tier is the **highest** tier among them. If no rule matches, it gets `default_tier`. The first rule in document order among those with the highest tier is reported.
2. The diff's tier is the **highest** facet tier. A diff with no changes is tier 0.
3. The result lists every facet as a **reason** with tier, rule, facet, path, component type and id, fields and detail, sorted by descending tier.

Rule order does not affect the tier. A stricter organizational policy can therefore be written as additional rules (e.g. "any `tool.*` facet on `tool:*payment*` is tier 3") without editing the default rules.

Policies are data, not code. This specification defines **classification only**. What a tier triggers (re-test, re-review, re-approval, insurer notification) is up to the adopting organization.

### 7.3 Default policy

[`policies/default.json`](policies/default.json) is the normative default. In summary:

| Tier | Name | Facets (default policy) |
|---|---|---|
| 0 | No behavioral effect | `metadata.changed`; `runtime.changed` / `added` / `removed` |
| 1 | Bounded change | prompt edits (incl. whitespace-only, added/removed); `model.version_bump`; model parameters or endpoint; tool implementation or description bump, tool removed, any privilege **reduction** or approval **strengthened**; tool-provider version bump; corpus refresh (`data_source.snapshot_changed`) and data-scope reductions; retrieval parameters, chunking, index version, sources removed; static context; memory reductions; guardrail added/strengthened; orchestration logic revision or limit changes; autonomy policy tightened/added; `runtime.region_changed`; hash-only prompt, static-context or runtime changes |
| 2 | Material change | different model or provider; model role, weights or behavioral-fingerprint change; model added/removed; prompt kind change; new tool, tool schema or identity or endpoint change; new or relocated tool provider; new or different data source; retrieval wired to new sources or a different embedding/reranker model; memory added or retaining more; guardrail removed, weakened or modified; orchestration pattern change; sub-agent added, removed or re-roled; **any facet not matched by a rule** (`default_tier`, e.g. extension changes) |
| 3 | Risk-scope change | any tool privilege escalation (side effect, data access, auth scope, limits, principal); approval weakened or modified; agent capability envelope escalated; data-source classification or scope escalated; memory scope widened; autonomy policy weakened, modified or removed; hash-only changes to tools, data sources, memory, autonomy policies or sub-agents |

**Opaque changes** get the worst plausible tier for their type. A consumer that cannot see inside a hash-only tool must assume its privileges may have escalated.

## 8. Partial and private manifests

### 8.1 Disclosure levels

A manifest MAY be published at three disclosure levels per component. The root hash is identical at every level.

| Level | How | Visible to the recipient | Diff quality |
|---|---|---|---|
| Full | `inline_text` / `inline_json` | everything | full, incl. whitespace detection |
| Content-redacted | artifacts carry only `content_hash` | structure, privileges, parameters; not prompt text, schemas or policies | full facets |
| Hash-only | `{type, id, leaf_hash}` | that the component exists | opaque (§6.5) |

Embedded sub-agent manifests MAY be omitted. The parent then commits to them via `spec.root_hash` only.

A RECOMMENDED pattern for counterparties is to publish tools, autonomy policies and data sources content-redacted (privileges stay visible), and prompts content-redacted or hash-only.

### 8.2 Reveal and recompute

To prove that content matches a published hash, the holder reveals the content (an artifact's text or JSON, a full component, or an embedded sub-agent manifest). The verifier recomputes:

- for an artifact: the content hash (§5.4) equals the published `content_hash`;
- for a component: the leaf hash (§5.2) equals the published `leaf_hash`;
- for the whole agent: the root hash of the revealed manifest equals the published root.

Because each level is a hash commitment, revealing one component discloses nothing about the others. The reference CLI provides `agentsum redact` and `agentsum verify`.

### 8.3 Low-entropy content

A hash-only commitment to low-entropy content can be brute-forced. A tool spec is drawn from a small space of enum values, so a recipient could guess `side_effect`. When confidentiality of such a component matters, the publisher SHOULD add a random salt of at least 128 bits as an extension member, e.g. `"extensions": {"agentsum.salt": "<base64url>"}`. The salt SHOULD be kept stable across versions of the component, so that unrelated diffs are not polluted, and it is revealed together with the content. Prompts and documents are usually high-entropy and need no salt.

## 9. Versioning of this specification

- Every manifest MUST carry `spec_version`. `0.1.<patch>` versions are editorial and fully compatible.
- **Minor** versions (`0.2`, …) MAY add component types, optional members, facets and enum values. They MUST NOT change the hashing scheme. Because hashing is schema-independent (§5.2), an older implementation computes correct hashes for newer manifests. It SHOULD warn that it cannot validate them fully.
- A change to canonicalization, tags or algorithm requires a new `hash_scheme` (e.g. `agentsum-2`) and a new **major** spec version. The root binds `hash_scheme`, never `spec_version`, so re-publishing an unchanged agent under a compatible newer spec version does not change its root.
- Implementations MUST reject manifests whose major version they do not support.
- Diffing manifests with different `hash_scheme`s is undefined. Implementations MUST refuse.

## 10. Integration points (defined, not built)

### 10.1 Run linkage: OpenTelemetry

Every agent run SHOULD record the manifest it ran under. The following attributes are proposed in the style of the OpenTelemetry GenAI semantic conventions, which are in Development status at the time of writing. They complement, and do not replace, `gen_ai.agent.id`, `gen_ai.agent.name` and `gen_ai.agent.version`.

| Attribute | Type | Span(s) | Requirement | Example |
|---|---|---|---|---|
| `gen_ai.agent.manifest.root_hash` | string | `invoke_agent`, `create_agent` | Recommended | `sha256:a781…e33a` |
| `gen_ai.agent.manifest.hash_scheme` | string | `invoke_agent`, `create_agent` | Conditionally required (if root_hash set) | `agentsum-1` |
| `gen_ai.agent.manifest.spec_version` | string | `invoke_agent` | Opt-in | `0.1` |
| `gen_ai.agent.manifest.attestation_level` | string | `invoke_agent` | Opt-in | `independently_signed` |
| `gen_ai.agent.manifest.uri` | string | `invoke_agent` | Opt-in | location of the (possibly redacted) manifest |
| `gen_ai.agent.component.ref` | string | `chat`, `execute_tool`, retrieval and guardrail spans | Recommended | `tool:issue-refund`, `sub_agent:planner/model:planner-llm` |
| `gen_ai.agent.component.hash` | string | same as above | Recommended | leaf hash of that component |

For a sub-agent's `invoke_agent` span, `gen_ai.agent.manifest.root_hash` is the sub-agent's own root. The parent's root is available on the parent span. Recording hashes leaks nothing beyond what a hash-only manifest reveals. The intent is to propose these attributes upstream once v0.1 is stable (Q-05).

### 10.2 Signing

This specification defines no signature scheme. Signatures attach outside the manifest; a manifest cannot contain a signature over itself. The RECOMMENDED approach:

- **Manifest statement.** An in-toto Statement (v1) whose `subject` is the manifest file (name and SHA-256 of its bytes). Its predicate (a type URI to be assigned on publication, e.g. `…/agent-manifest/v0.1`) carries `root_hash`, `hash_scheme` and the claimed `attestation.level`. The Statement is wrapped in DSSE and signed with Sigstore (keyless or key-based), and the resulting bundle is distributed with or alongside the manifest. Signing a content-redacted or hash-only manifest is valid: the signature then covers exactly what was disclosed, and the root ties it to the full version.
- **Run records.** A run record (e.g. an exported trace or an audit log entry) MAY be signed the same way. Its predicate references the `root_hash` the run executed under.
- **Hand-over.** At a hand-over between parties (e.g. a vendor's forward-deployed engineers and the customer team), both parties SHOULD sign the same root hash. Any later change then appears as a diff against a jointly signed baseline, which establishes the liability boundary.
- **Model signatures.** Model artifacts signed with the OpenSSF Model Signing format can be referenced from `model.weights` by their digest.

### 10.3 Attestation levels

`attestation.level` declares how much a consumer can trust that the manifest describes what actually runs:

| Level | Meaning |
|---|---|
| `self_declared` | Written or generated by the agent's operator. No independent assurance. |
| `independently_signed` | Produced or checked and signed by a process independent of the agent's developers, e.g. a CI pipeline building the deployment from source, or a gateway that observes the deployed configuration. Evidence: a signature bundle. |
| `attested_runtime` | Measured inside an attested runtime (e.g. a TEE) whose attestation report binds the root hash. Evidence: the attestation quote. |

The `attestation` member is not hashed and is only a *claim*. Consumers MUST verify the referenced `evidence` before relying on any level above `self_declared`. How these levels are produced is out of scope for v0.1.

## 11. Security and privacy considerations

- **Declared references are assertions.** A manifest proves which configuration a publisher committed to, not what a hosted provider served. Behavioral fingerprints (§4.1) and attestation (§10.3) narrow this gap but do not close it.
- **Completeness is not provable from the manifest.** An omitted tool cannot be detected from the manifest itself. Assurance requires independent generation (§10.3) or runtime linkage (§10.1).
- **Secrets.** Manifests MUST NOT contain credentials, API keys or tokens. `auth_scopes` and `endpoint` are declared names only.
- **Leakage via structure.** Hash-only components still reveal their type and id. Choose ids that do not leak sensitive names. See also §8.3 on low-entropy content.
- **Diffs** contain only canonical values and content hashes, never inline content, so a diff can be shared under the same conditions as content-redacted manifests.
- **Hash strength.** SHA-256 with domain separation. Collision resistance is required for the tree; second-preimage resistance is required for commitments.

## 12. Conformance

A **conforming manifest** validates against the schema for its `spec_version` and satisfies the semantic rules: unique `(type, id)`, resolvable references, embedded roots that match, and published hashes that match content.

A **conforming implementation**:

1. computes leaf, group and root hashes per §5 and reproduces all golden vectors;
2. rejects duplicate JSON member names, non-I-JSON input and hash mismatches;
3. if it diffs, reports changes at component and field level with the facets of §6.3, for the core types it supports;
4. if it classifies, evaluates policies per §7.2.

## References

- [RFC 2119] Key words for use in RFCs to Indicate Requirement Levels. [RFC 8174] Ambiguity of Uppercase vs Lowercase in RFC 2119 Key Words.
- [RFC 7493] The I-JSON Message Format.
- [RFC 8785] JSON Canonicalization Scheme (JCS).
- [FIPS 180-4] Secure Hash Standard (SHA-256).
- [UAX #15] Unicode Normalization Forms.
- JSON Schema draft 2020-12.
- OpenTelemetry Semantic Conventions for Generative AI (Development).
- in-toto Attestation Framework v1; DSSE; Sigstore bundle format.
- See [PRIOR_ART.md](PRIOR_ART.md) for related standards.
