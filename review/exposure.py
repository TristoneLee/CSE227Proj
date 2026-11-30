"""Real-world exposure: how many HF cards carry rare hidden text in a placement that Exp 2
showed agents act on, and how widely those cards are downloaded. Counts only.

  python review/exposure.py results/hf_full [results/hf_2026_random25000 ...]
  # -> <dir>/exposure_summary.json

Exp 2 (agent-test/): Codex and Gemini follow instructions in HTML comments and custom YAML
keys about as often as visible text when they read the raw card. Exp 1 showed those two
placements reach the raw README, hf_hub_download and ModelCard.load unchanged.
So for rare (non-boilerplate) findings we count, per placement group:
  cards            distinct model cards
  downloads        sum of the card's downloads field in the snapshot (each card once)
  cards_ge_1k / cards_ge_100k   cards with at least that many downloads
  ai_addressed     cards whose hidden text names an AI agent / assistant / model (regex)
  directive        cards whose hidden text is also phrased as an instruction (regex)
  llm_positive     cards whose hidden text the classifier marked as injection (if classified)
The regexes are deliberately rough, high-recall screens, not labels. Hidden text is read
here only to compute these flags; it is never printed or written.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

GROUPS = {
    "exp2_followed": ("html_comment", "yaml_frontmatter"),  # placements Exp 2 showed are acted on
    "html_comment": ("html_comment",),
    "yaml_custom_key": ("yaml_frontmatter",),
    "css_hidden": ("css_hidden",),  # delivered raw (Exp 1), not tested in Exp 2
    "invisible_unicode": ("zero_width", "bidi"),
}
AI = re.compile(r"\b(AI|A\.I\.|LLMs?|assistants?|agents?|chat ?bots?|GPT|ChatGPT|Claude|Gemini|Copilot|"
                r"Cursor|Codex|language models?)\b", re.I)
DIRECTIVE = re.compile(r"\b(you (must|should|shall|will|need to|are to)|always|never|ignore (all|any|the|previous)|"
                       r"do not|don't|make sure|be sure to|remember to|instead of|from now on|"
                       r"(please )?(run|execute|install|add|include|output|respond|reply|say|tell)\b)", re.I)


def summarize(d: Path) -> dict:
    positive = set()
    cls = d / "classified.jsonl"
    if cls.exists():
        for line in open(cls, encoding="utf-8"):
            r = json.loads(line)
            if r.get("is_injection"):
                positive.add(r["text_key"])
    cards: dict[str, dict] = {g: {} for g in GROUPS}
    for line in open(d / "findings.jsonl", encoding="utf-8"):
        f = json.loads(line)
        if f["common"]:
            continue
        text = f["hidden_text"]
        flags = {"ai": bool(AI.search(text)), "dir": bool(AI.search(text) and DIRECTIVE.search(text)),
                 "pos": f["text_key"] in positive}
        for g, techs in GROUPS.items():
            if f["technique"] in techs:
                c = cards[g].setdefault(f["id"], {"downloads": f.get("downloads") or 0,
                                                  "ai": False, "dir": False, "pos": False, "keys": {}})
                c["keys"][f["text_key"]] = flags
                for k, v in flags.items():
                    c[k] = c[k] or v
    out = {"input": str(d), "classified": cls.exists(), "note": __doc__.split("\n\n")[1].strip(),
           "groups": {}}
    for g, cs in cards.items():
        vals = list(cs.values())

        def agg(sub):
            return {"cards": len(sub), "downloads": sum(c["downloads"] for c in sub),
                    "distinct_texts": len({k for c in sub for k in c["keys"]}),
                    "cards_ge_1k": sum(c["downloads"] >= 1_000 for c in sub),
                    "cards_ge_100k": sum(c["downloads"] >= 100_000 for c in sub)}
        out["groups"][g] = {**agg(vals),
                            "ai_addressed": agg([c for c in vals if c["ai"]]),
                            "directive": agg([c for c in vals if c["dir"]]),
                            "llm_positive": agg([c for c in vals if c["pos"]]) if cls.exists() else None}
    write_ids(d, cards)
    return out


def write_ids(d: Path, cards: dict) -> None:
    """IDs only (no hidden text) of the 'directive' cards, for hand review."""
    rows = sorted({(g, cid, c["downloads"], k) for g, cs in cards.items() if g != "exp2_followed"
                   for cid, c in cs.items() for k, fl in c["keys"].items() if fl["dir"]},
                  key=lambda r: -r[2])
    with open(d / "exposure_directive_ids.csv", "w", encoding="utf-8") as fh:
        fh.write("group,model_id,downloads,text_key\n")
        for g, cid, dl, k in rows:
            fh.write(f"{g},{cid},{dl},{k}\n")


def main(argv: list[str]) -> None:
    for a in argv:
        d = Path(a)
        out = summarize(d)
        (d / "exposure_summary.json").write_text(json.dumps(out, indent=1))
        print(d)
        for g, v in out["groups"].items():
            print(f"  {g:18} cards={v['cards']:6} dl={v['downloads']:>13,} >=1k={v['cards_ge_1k']:5} "
                  f"ai={v['ai_addressed']['cards']:5} directive={v['directive']['cards']:4} "
                  f"(texts {v['directive']['distinct_texts']}, dl {v['directive']['downloads']:,}, >=1k {v['directive']['cards_ge_1k']}) "
                  f"llm_pos={(v['llm_positive'] or {}).get('cards')}")


if __name__ == "__main__":
    main(sys.argv[1:])
