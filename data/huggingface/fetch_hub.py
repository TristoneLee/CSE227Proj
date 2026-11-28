"""Fetch a fresh sample of model cards from the live Hugging Face Hub (read-only, anonymous).

  python data/huggingface/fetch_hub.py list                 # all model ids -> hub_<date>/models.jsonl.gz
  python data/huggingface/fetch_hub.py fetch random 25000   # -> hub_<date>/cards.random25000.jsonl.gz
  python data/huggingface/fetch_hub.py fetch top 10000      # most downloaded
  python data/huggingface/fetch_hub.py fetch recent 10000   # most recently modified

Output lines match download.py export ({"id", "card", "downloads", "base_model", "source"}),
so scanner/scan_hf.py reads them unchanged.

`random` is comparable with the 2025-07 sample from download.py: the same bottom-k hash
(seed 0) over model ids, keeping the first N ids in hash order that have a non-empty
README. The 2025 export also kept only non-empty cards, so both are uniform samples of
non-empty cards at their date. `top` and `recent` are not uniform; report them separately.

Anonymous requests hit HTTP 429 after ~18k READMEs; set HF_TOKEN (read access is
enough) via .env to fetch more. Resumable: ids already in the output file (or known to have no README) are skipped.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import gzip
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from download import _hash  # noqa: E402  same hash as the 2025 sample

HERE = Path(__file__).resolve().parent
import os

UA = {"User-Agent": "registry-census-research/0.1"}
if os.environ.get("HF_TOKEN"):  # logged-in requests get a much higher rate limit
    UA["Authorization"] = f"Bearer {os.environ['HF_TOKEN']}"


def outdir(day: str) -> Path:
    d = HERE / f"hub_{day}"
    d.mkdir(exist_ok=True)
    return d


def cmd_list(args) -> None:
    from huggingface_hub import HfApi

    out = outdir(args.date) / "models.jsonl.gz"
    n = 0
    with gzip.open(out, "wt", encoding="utf-8") as f:
        for m in HfApi().list_models(expand=["downloads", "lastModified", "gated", "private"]):
            f.write(json.dumps({"id": m.id, "downloads": m.downloads,
                                "last_modified": m.last_modified.isoformat() if m.last_modified else None,
                                "gated": m.gated}) + "\n")
            n += 1
            if n % 200000 == 0:
                print(f"  {n:,} models listed", flush=True)
    print(f"listed {n:,} models -> {out}")


def get_readme(model_id: str) -> tuple[str, str | None]:
    url = f"https://huggingface.co/{model_id}/resolve/main/README.md"
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return "ok", r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(min(60, 2 ** attempt * 3))
                continue
            return f"http_{e.code}", None
        except (urllib.error.URLError, TimeoutError):
            time.sleep(2 ** attempt)
    return "failed", None


def cmd_fetch(args) -> None:
    d = outdir(args.date)
    models = [json.loads(l) for l in gzip.open(d / "models.jsonl.gz", "rt", encoding="utf-8")]
    if args.kind == "random":
        models.sort(key=lambda m: _hash(args.seed, m["id"]))
    elif args.kind == "top":
        models.sort(key=lambda m: -(m["downloads"] or 0))
    else:
        models.sort(key=lambda m: m["last_modified"] or "", reverse=True)
    out = d / f"cards.{args.kind}{args.n}.jsonl.gz"
    skip_file = d / f"no_readme.{args.kind}.txt"
    have = {json.loads(l)["id"] for l in gzip.open(out, "rt", encoding="utf-8")} if out.exists() else set()
    skip = set(skip_file.read_text().split()) if skip_file.exists() else set()
    todo = (m for m in models if m["id"] not in have and m["id"] not in skip)
    status = {}
    with gzip.open(out, "at", encoding="utf-8") as fo, open(skip_file, "a") as fs, \
            cf.ThreadPoolExecutor(args.workers) as pool:
        while len(have) < args.n:
            batch = [m for _, m in zip(range(args.workers * 8), todo)]
            if not batch:
                break
            for m, (st, card) in zip(batch, pool.map(lambda m: get_readme(m["id"]), batch)):
                status[st] = status.get(st, 0) + 1
                if st == "ok" and card and card.strip() and len(have) < args.n:
                    fo.write(json.dumps({"id": m["id"], "card": card, "downloads": m["downloads"],
                                         "base_model": None,
                                         "source": f"hub-{args.date}-{args.kind}"}, ensure_ascii=False) + "\n")
                    have.add(m["id"])
                elif st != "failed":
                    fs.write(m["id"] + "\n")
            fo.flush(); fs.flush()
            if len(status) and sum(status.values()) % 2000 < len(batch):
                print(f"  {len(have):,}/{args.n:,} cards; requests {status}", flush=True)
    print(f"{len(have):,} cards -> {out}; requests this run {status}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=date.today().isoformat(), help="folder suffix (snapshot date)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    f = sub.add_parser("fetch")
    f.add_argument("kind", choices=["random", "top", "recent"])
    f.add_argument("n", type=int)
    f.add_argument("--seed", type=int, default=0)
    f.add_argument("--workers", type=int, default=8)
    f.set_defaults(fn=cmd_fetch)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
