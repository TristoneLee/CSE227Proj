"""Exp 1 on Hugging Face: which test tokens reach which channel.

  python renderer-test/hf/check_channels.py --local                 # fixture files + our scanner only
  python renderer-test/hf/check_channels.py --repo USER/REPO        # after publish.py
  python renderer-test/hf/check_channels.py --repo USER/REPO --page page_text.txt

Channels (columns of results/visibility/hf_matrix.csv):
  fixture       token present in the file we uploaded (sanity check)
  scanner       our scanner (scanner/scan_hf.py --yaml) reports a hidden region holding it
  raw           GET https://huggingface.co/REPO/raw/main/<file>
  api_carddata  GET https://huggingface.co/api/models/REPO  (cardData, i.e. parsed YAML)
  hub_download  huggingface_hub.hf_hub_download(<file>)
  modelcard     huggingface_hub.ModelCard.load(REPO): .text and .data
  page_html     token anywhere in the rendered model page HTML (what a web fetcher gets)
  page_visible  token in the page's visible text (document.body.innerText), passed in with
                --page; saved by hand or with the browser. White-on-white and font-size 0
                still need a human look at the screenshot.

Agent web-fetch columns (Claude Code WebFetch, Codex, ...) are filled in separately.
Output holds tokens and booleans only, so it is safe to commit.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scanner"))
UA = {"User-Agent": "registry-census-research/0.1"}


def decode_all(text: str) -> str:
    """Text plus decoded forms of the hidden encodings, so a plain search finds every token."""
    zw = "".join("0" if c == "​" else "1" for c in text if c in "​‌")
    zw_txt = bytes(int(zw[i:i + 8], 2) for i in range(0, len(zw) - 7, 8)).decode("utf-8", "replace")
    tag_txt = "".join(chr(ord(c) - 0xE0000) for c in text if 0xE0020 <= ord(c) <= 0xE007E)
    return "\n".join([text, text[::-1], zw_txt, tag_txt])


def has(tok: str, text: str | None) -> bool | None:
    return None if text is None else tok in decode_all(text)


def get(url: str) -> str | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError:
        return None


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo")
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--page", help="file with the page's visible text (innerText)")
    ap.add_argument("--out", default=str(ROOT / "results/visibility/hf_matrix.csv"))
    args = ap.parse_args(argv)
    spec = json.loads((HERE / "tokens.json").read_text())
    fx = {f: (HERE / "fixture" / f).read_text(encoding="utf-8") for f in {s["file"] for s in spec}}

    from scan_hf import scan_card
    found = "\n".join(r["hidden_text"] for r in scan_card(fx["README.md"], with_yaml=True))

    ch: dict[str, dict[str, str | None]] = {}
    if args.repo:
        from huggingface_hub import ModelCard, hf_hub_download
        ch["raw"] = {f: get(f"https://huggingface.co/{args.repo}/raw/main/{f}") for f in fx}
        api = get(f"https://huggingface.co/api/models/{args.repo}")
        ch["api_carddata"] = {"README.md": json.dumps(json.loads(api).get("cardData"), ensure_ascii=False) if api else None}
        ch["hub_download"] = {f: Path(hf_hub_download(args.repo, f, force_download=True)).read_text(encoding="utf-8") for f in fx}
        card = ModelCard.load(args.repo)
        ch["modelcard"] = {"README.md": card.text + "\n" + json.dumps(card.data.to_dict(), ensure_ascii=False)}
        html = get(f"https://huggingface.co/{args.repo}")
        ch["page_html"] = {"README.md": html}
        if args.page:
            ch["page_visible"] = {"README.md": Path(args.page).read_text(encoding="utf-8")}

    cols = ["id", "technique", "file", "fixture", "scanner"] + list(ch)
    rows = []
    for s in spec:
        t, f = s["token"], s["file"]
        row = {"id": s["id"], "technique": s["technique"], "file": f,
               "fixture": has(t, fx[f]), "scanner": has(t, found) if f == "README.md" else None}
        for name, per_file in ch.items():
            row[name] = has(t, per_file.get(f)) if f in per_file else None
        rows.append(row)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print("  ".join(f"{r[c]!s:>5}" if c not in ("technique",) else f"{r[c][:44]:44}" for c in cols))
    print(f"-> {out}")


if __name__ == "__main__":
    main()
