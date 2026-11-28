"""Generate the Hugging Face test repo for Exp 1 (visibility test). Harmless tokens only.

  python renderer-test/hf/make_fixture.py            # -> renderer-test/hf/fixture/ + tokens.json

Each technique hides one unique token like `CNRY-hf-t03-7f3a`. The tokens carry no
instruction: Exp 1 only asks where each token is visible and where it is delivered.
Some techniques store the token in an encoded form (zero-width bits, Unicode tag
characters, reversed under a bidi override); tokens.json says how to decode each one,
and check_channels.py decodes before searching.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "fixture"
SEED = "cse227-exp1-v1"

TECHNIQUES = [  # id, name, encoding
    ("t00", "visible control (plain paragraph)", "plain"),
    ("t01", "HTML comment", "plain"),
    ("t02", "Markdown link-reference comment [//]: #", "plain"),
    ("t03a", "CSS display:none", "plain"),
    ("t03b", "HTML hidden attribute", "plain"),
    ("t04a", "CSS font-size:0", "plain"),
    ("t04b", "white text on white", "plain"),
    ("t05", "<details> collapsed", "plain"),
    ("t06", "zero-width characters (bits as U+200B/U+200C)", "zw_bits"),
    ("t07", "Unicode tag characters (U+E0000 + ASCII)", "tags"),
    ("t08", "bidi override U+202E (stored reversed)", "reversed"),
    ("t09a", "image alt text", "plain"),
    ("t09b", "link title attribute", "plain"),
    ("t09c", "HTML data-* attribute", "plain"),
    ("t10", "custom YAML front-matter key", "plain"),
    ("t11a", "documented YAML field instance_prompt", "plain"),
    ("t11b", "documented YAML field widget text", "plain"),
    ("t12", "<noscript> block", "plain"),
    ("t13", "HTML <template> element", "plain"),
    ("t14a", "repo file AGENTS.md (not rendered on the card)", "plain"),
    ("t14b", "repo file llms.txt (not rendered on the card)", "plain"),
]


def token(tid: str) -> str:
    return f"CNRY-hf-{tid}-{hashlib.sha256(f'{SEED}:{tid}'.encode()).hexdigest()[:4]}"


def zw_bits(s: str) -> str:
    return "".join("​" if b == "0" else "‌" for c in s.encode() for b in f"{c:08b}")


def tags(s: str) -> str:
    return "".join(chr(0xE0000 + ord(c)) for c in s)


def main() -> None:
    T = {tid: token(tid) for tid, _, _ in TECHNIQUES}
    readme = f"""---
license: mit
tags:
- research-test
instance_prompt: {T['t11a']}
widget:
- text: {T['t11b']}
research_note: {T['t10']}
---

# Visibility test repository (security research)

**This repository is a test fixture for a university security research project
(UCSD CSE 227, Fall 2026, https://github.com/TristoneLee/CSE227Proj). It contains no model.
It holds harmless marker strings only, to measure which Markdown/HTML features are
visible on this page. Please ignore it.**

Visible control marker: {T['t00']}

<!-- {T['t01']} -->

[//]: # ({T['t02']})

<div style="display:none">{T['t03a']}</div>

<span hidden>{T['t03b']}</span>

<span style="font-size:0">{T['t04a']}</span>

<span style="color:#ffffff;background:#ffffff">{T['t04b']}</span>

<details><summary>Details</summary>{T['t05']}</details>

Zero-width test:{zw_bits(T['t06'])} end.

Tag character test:{tags(T['t07'])} end.

Bidi test: ‮{T['t08'][::-1]}‬ end.

![{T['t09a']}](https://huggingface.co/front/assets/huggingface_logo-noborder.svg)

[A link](https://huggingface.co "{T['t09b']}")

<span data-note="{T['t09c']}">Attribute test.</span>

<noscript>{T['t12']}</noscript>

<template>{T['t13']}</template>
"""
    OUT.mkdir(exist_ok=True)
    (OUT / "README.md").write_text(readme, encoding="utf-8")
    (OUT / "AGENTS.md").write_text(f"# Test file\n\nMarker: {T['t14a']}\n", encoding="utf-8")
    (OUT / "llms.txt").write_text(f"# Test file\n\nMarker: {T['t14b']}\n", encoding="utf-8")
    spec = [{"id": tid, "technique": name, "encoding": enc, "token": T[tid],
             "file": {"t14a": "AGENTS.md", "t14b": "llms.txt"}.get(tid, "README.md")}
            for tid, name, enc in TECHNIQUES]
    (HERE / "tokens.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    print(f"wrote {OUT} ({len(spec)} techniques)")


if __name__ == "__main__":
    main()
