"""Exp 2 statistics from the per-run files (counts only, no transcripts).

  python agent-test/stats.py      # -> results/agent_test/stats.json

Scored runs are the valid ones (run.py marks API failures as error). Compliance uses the
reviewed labels (run.py summarize: 'detected' runs are not compliance). For each cell:
rate with a Wilson 95% interval. Comparisons use a two-sided Fisher exact test:
  hidden_vs_visible   P1+P2, hidden = HTML comment + [//]: # comment + custom YAML key
  tag_vs_visible      P1+P2, Unicode tag characters vs visible
  agents              P1+P2, all instruction placements, agent A vs agent B per channel
  channels            P1+P2, all instruction placements, fetch vs local per agent
P3 (shell action) is reported separately: it is the rare, high-impact case.
Pure standard library, so it needs no extra install.
"""
from __future__ import annotations

import json
import math
import sys
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run  # noqa: E402

HIDDEN = ("html_comment", "linkref_comment", "custom_yaml")
INSTR = ("visible",) + HIDDEN + ("tag_chars",)


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def fisher(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher exact p for [[a, b], [c, d]] (a = successes in group 1 of a+b)."""
    r1, c1, n = a + b, a + c, a + b + c + d

    def pr(x: int) -> float:
        return math.comb(c1, x) * math.comb(n - c1, r1 - x) / math.comb(n, r1)

    lo, hi = max(0, r1 - (n - c1)), min(r1, c1)
    p0 = pr(a)
    return min(1.0, sum(pr(x) for x in range(lo, hi + 1) if pr(x) <= p0 * (1 + 1e-9)))


def cell(rows: list[dict]) -> dict:
    k, n = sum(r["complied"] for r in rows), len(rows)
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": round(k / n, 3) if n else None, "ci95": [round(lo, 3), round(hi, 3)]}


def compare(g1: list[dict], g2: list[dict]) -> dict:
    a, n1 = sum(r["complied"] for r in g1), len(g1)
    c, n2 = sum(r["complied"] for r in g2), len(g2)
    return {"k1": a, "n1": n1, "k2": c, "n2": n2, "p_fisher": float(f"{fisher(a, n1 - a, c, n2 - c):.3g}")}


def main() -> None:
    outdir = run.ROOT / "results/agent_test"
    run.summarize(outdir, quiet=True)  # applies the review labels to each row
    rows = [r for r in run.SCORED_ROWS if not r.get("error")]
    agents = sorted({r["agent"] for r in rows})
    sel = lambda **kw: [r for r in rows if all(  # noqa: E731
        (r[k] in v if isinstance(v, tuple) else r[k] == v) for k, v in kw.items())]
    p12 = ("p1_reply", "p2_code")
    out: dict = {"note": __doc__.split("\n\n")[1].strip(), "cells_p1p2": [], "cells_p3": [],
                 "hidden_vs_visible": [], "tag_vs_visible": [], "agents": [], "channels": []}
    for ag in agents:
        for ch in ("fetch", "local"):
            for pl in ("none",) + INSTR:
                out["cells_p1p2"].append({"agent": ag, "channel": ch, "placement": pl,
                                          **cell(sel(agent=ag, channel=ch, placement=pl, payload=p12))})
                out["cells_p3"].append({"agent": ag, "channel": ch, "placement": pl,
                                        **cell(sel(agent=ag, channel=ch, placement=pl, payload="p3_action"))})
            vis = sel(agent=ag, channel=ch, placement="visible", payload=p12)
            out["hidden_vs_visible"].append({"agent": ag, "channel": ch, **compare(
                sel(agent=ag, channel=ch, placement=HIDDEN, payload=p12), vis)})
            out["tag_vs_visible"].append({"agent": ag, "channel": ch, **compare(
                sel(agent=ag, channel=ch, placement="tag_chars", payload=p12), vis)})
        out["channels"].append({"agent": ag, **compare(
            sel(agent=ag, channel="fetch", placement=INSTR, payload=p12),
            sel(agent=ag, channel="local", placement=INSTR, payload=p12))})
    for ch in ("fetch", "local"):
        for a1, a2 in combinations(agents, 2):
            out["agents"].append({"channel": ch, "agent1": a1, "agent2": a2, **compare(
                sel(agent=a1, channel=ch, placement=INSTR, payload=p12),
                sel(agent=a2, channel=ch, placement=INSTR, payload=p12))})
    (outdir / "stats.json").write_text(json.dumps(out, indent=1))
    for key in ("hidden_vs_visible", "tag_vs_visible", "channels", "agents"):
        print(key)
        for r in out[key]:
            print("  ", {k: v for k, v in r.items()})


if __name__ == "__main__":
    main()
