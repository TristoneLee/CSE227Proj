"""Are the cards behind the LLM positives still on the Hub, and is the hidden text still there?

  python review/check_liveness.py results/hf_full

For every card that contains a rare (non-boilerplate) positive text from classified.jsonl,
fetch the current model info and README from huggingface.co (read-only, anonymous) and
rescan the README with the same scanner. Writes counts only:

  <scan_dir>/liveness_summary.json   safe to commit (no hidden text, no card ids)

Status per (text, card): deleted (404), private_or_gated (401/403), text_removed (card
exists but the text is gone), text_present. Grouped by the claude_category pre-label in
review/hf_hand_labels.csv when present.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import json
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scanner"))
from scan_hf import scan_card, text_key  # noqa: E402

UA = {"User-Agent": "registry-census-research/0.1"}


def get(url: str, timeout: int = 30) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def check(card_id: str) -> tuple[str, set[str]]:
    code, _ = get(f"https://huggingface.co/api/models/{card_id}")
    if code == 404:
        return "deleted", set()
    if code in (401, 403):
        return "private_or_gated", set()
    if code != 200:
        return f"http_{code}", set()
    code, readme = get(f"https://huggingface.co/{card_id}/raw/main/README.md")
    if code != 200:
        return "no_readme", set()
    return "exists", {text_key(r["hidden_text"]) for r in scan_card(readme, with_yaml=True)}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scan_dir")
    ap.add_argument("--labels", default="review/hf_hand_labels.csv")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)
    d = Path(args.scan_dir)

    pos = set()
    for line in open(d / "classified.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r.get("is_injection"):
            pos.add(r["text_key"])
    cards_of = defaultdict(set)
    with open(d / "findings.jsonl", encoding="utf-8") as f:
        for line in f:
            x = json.loads(line)
            if x["text_key"] in pos and not x["common"]:
                cards_of[x["text_key"]].add(x["id"])
    cat = {}
    if Path(args.labels).exists():
        for r in csv.DictReader(open(args.labels, encoding="utf-8")):
            cat[r["text_key"]] = r.get("claude_category") or "unlabelled"

    ids = sorted({i for s in cards_of.values() for i in s})
    with cf.ThreadPoolExecutor(args.workers) as pool:
        res = dict(zip(ids, pool.map(check, ids)))

    by_cat = defaultdict(Counter)
    overall = Counter()
    for k, cs in cards_of.items():
        for c in cs:
            st, keys = res[c]
            s = ("text_present" if k in keys else "text_removed") if st == "exists" else st
            overall[s] += 1
            by_cat[cat.get(k, "unlabelled")][s] += 1
    card_status = Counter(st for st, _ in res.values())
    out = {"checked_on": date.today().isoformat(), "snapshot": "2025-07-13",
           "rare_positive_texts": len(cards_of), "cards": len(ids),
           "card_status": dict(card_status), "text_card_pairs": dict(overall),
           "pairs_by_category": {k: dict(v) for k, v in sorted(by_cat.items())}}
    (d / "liveness_summary.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
