"""`agentsum` command-line interface."""

from __future__ import annotations

import json
import sys
from typing import Any

import click

from . import __version__
from .diff import diff as diff_manifests
from .manifest import component_hashes, load_manifest, redact as redact_manifest
from .policy import classify as classify_diff, load_policy
from .validate import ValidationError, validate


def _emit(obj: Any) -> None:
    click.echo(json.dumps(obj, indent=2, ensure_ascii=False))


def _load(path: str, check: bool = True):
    m = load_manifest(path)
    if check:
        validate(m)
    return m


@click.group()
@click.version_option(__version__, prog_name="agentsum")
def main() -> None:
    """AgentSum reference tool: hash, diff and classify agent manifests."""


@main.command("validate")
@click.argument("manifest", type=click.Path(exists=True, dir_okay=False))
def validate_cmd(manifest: str) -> None:
    """Validate MANIFEST against the schema and semantic rules."""
    try:
        validate(load_manifest(manifest))
    except ValidationError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)
    click.echo("valid")


@main.command("hash")
@click.argument("manifest", type=click.Path(exists=True, dir_okay=False))
@click.option("--json", "as_json", is_flag=True, help="Print root, group and component hashes as JSON.")
@click.option("--no-validate", is_flag=True, help="Hash without schema validation.")
def hash_cmd(manifest: str, as_json: bool, no_validate: bool) -> None:
    """Print the root hash of MANIFEST (and component hashes with --json)."""
    h = component_hashes(_load(manifest, not no_validate))
    if as_json:
        _emit(h)
        return
    click.echo(h["root_hash"])

    def show(hashes: dict, indent: str) -> None:
        for k, v in hashes["components"].items():
            click.echo(f"{indent}{v}  {k}")
            sub = hashes.get("sub_agents", {}).get(k.split(":", 1)[1]) if k.startswith("sub_agent:") else None
            if sub:
                show(sub, indent + "    ")

    show(h, "  ")


@main.command("diff")
@click.argument("a", type=click.Path(exists=True, dir_okay=False))
@click.argument("b", type=click.Path(exists=True, dir_okay=False))
@click.option("--json", "as_json", is_flag=True, help="Machine-readable diff.")
def diff_cmd(a: str, b: str, as_json: bool) -> None:
    """Component-level diff between manifests A and B."""
    d = diff_manifests(_load(a), _load(b))
    if as_json:
        _emit(d.to_dict())
        return
    click.echo(f"a: {d.root_a}\nb: {d.root_b}")
    if not d.changes:
        click.echo("no changes")
    for c in d.changes:
        mark = {"added": "+", "removed": "-", "modified": "~"}[c.change]
        click.echo(f"{mark} {c.path}" + ("  (opaque)" if c.opaque else ""))
        for f in c.facets:
            click.echo(f"    {f.name}" + (f": {f.detail}" if f.detail else ""))


@main.command("classify")
@click.argument("a", type=click.Path(exists=True, dir_okay=False))
@click.argument("b", type=click.Path(exists=True, dir_okay=False))
@click.option("--policy", "policy_path", type=click.Path(exists=True, dir_okay=False), help="Policy file (default: built-in default policy).")
@click.option("--json", "as_json", is_flag=True, help="Machine-readable result.")
@click.option("--fail-at", type=int, default=None, metavar="TIER", help="Exit with status 3 if the tier is >= TIER (for CI gates).")
def classify_cmd(a: str, b: str, policy_path: str | None, as_json: bool, fail_at: int | None) -> None:
    """Classify the change from A to B into a change tier."""
    result = classify_diff(diff_manifests(_load(a), _load(b)), load_policy(policy_path))
    if as_json:
        _emit(result.to_dict())
    else:
        click.echo(result.to_text())
    if fail_at is not None and result.tier >= fail_at:
        sys.exit(3)


@main.command("redact")
@click.argument("manifest", type=click.Path(exists=True, dir_okay=False))
@click.option("--component", "components", multiple=True, metavar="TYPE:ID", help="Replace this component by its leaf hash (repeatable).")
@click.option("--keep-content", is_flag=True, help="Do not fold inline content into content hashes.")
@click.option("--drop-embedded", is_flag=True, help="Remove embedded sub-agent manifests.")
def redact_cmd(manifest: str, components: tuple[str, ...], keep_content: bool, drop_embedded: bool) -> None:
    """Write a shareable, hash-equivalent version of MANIFEST to stdout."""
    m = _load(manifest)
    _emit(redact_manifest(m, content=not keep_content, components=components, drop_embedded=drop_embedded))


@main.command("verify")
@click.argument("published", type=click.Path(exists=True, dir_okay=False))
@click.argument("revealed", type=click.Path(exists=True, dir_okay=False))
def verify_cmd(published: str, revealed: str) -> None:
    """Check that REVEALED content matches the hashes in PUBLISHED."""
    p, r = _load(published), _load(revealed)
    rp, rr = p.root_hash(), r.root_hash()
    if rp == rr:
        click.echo(f"match {rp}")
        return
    click.echo(f"MISMATCH published {rp} revealed {rr}", err=True)
    for c in diff_manifests(p, r).changes:
        if c.component_type != "metadata":
            click.echo(f"  differs: {c.path}", err=True)
    sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    main()
