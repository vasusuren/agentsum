"""Regenerate expected outputs for examples/ (diff.json, tier.json, public variants).

Run after an intentional change to the examples or the reference library, then
review the git diff: these files are golden outputs checked by the test suite.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agent_manifest as am  # noqa: E402

# Examples whose manifests are not named v1/v2: name -> [(a, b, output suffix)]
PAIRS = {
    "coding-agent-benchmark": [
        ("cc", "pi", "cc-pi"),
        ("cc", "cc-relay", "cc-scaffold"),
        ("pi", "pi-route", "pi-route"),
    ]
}

# Components published hash-only in the "public" variants of an example.
PUBLIC_REDACTIONS = {"customer-support": ["tool:issue-refund"]}


def write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    for ex in sorted(p for p in (ROOT / "examples").iterdir() if p.is_dir()):
        if ex.name in PAIRS:
            for x, y, suffix in PAIRS[ex.name]:
                a, b = am.load_manifest(ex / f"{x}.json"), am.load_manifest(ex / f"{y}.json")
                am.validate(a)
                am.validate(b)
                d = am.diff(a, b)
                write(ex / f"diff-{suffix}.json", d.to_dict())
                write(ex / f"tier-{suffix}.json", am.classify(d).to_dict())
                print(f"{ex.name} {suffix}: tier {am.classify(d).tier}")
            continue
        a, b = am.load_manifest(ex / "v1.json"), am.load_manifest(ex / "v2.json")
        am.validate(a)
        am.validate(b)
        d = am.diff(a, b)
        write(ex / "diff.json", d.to_dict())
        write(ex / "tier.json", am.classify(d).to_dict())
        if ex.name in PUBLIC_REDACTIONS:
            for v in ("v1", "v2"):
                m = am.load_manifest(ex / f"{v}.json")
                pub = am.redact(m, content=True, components=PUBLIC_REDACTIONS[ex.name])
                write(ex / f"{v}.public.json", pub)
            pa, pb = am.load_manifest(ex / "v1.public.json"), am.load_manifest(ex / "v2.public.json")
            write(ex / "tier.public.json", am.classify(am.diff(pa, pb)).to_dict())
        print(f"{ex.name}: tier {am.classify(d).tier}")


if __name__ == "__main__":
    main()
