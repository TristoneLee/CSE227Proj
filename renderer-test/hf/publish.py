"""Upload the Exp 1 fixture to a public Hugging Face test repo, or take it down afterwards.

  set -a; source .env; set +a                      # HF_TOKEN with write access, never in git or chat
  python renderer-test/hf/publish.py USER/cse227-visibility-test
  python renderer-test/hf/publish.py USER/cse227-visibility-test --delete    # after the runs

The repo must be public so that anonymous web fetchers (agents) can read the page.
It holds harmless marker strings and a visible note saying it is a research fixture.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo", help="USER/REPO")
    ap.add_argument("--delete", action="store_true")
    args = ap.parse_args(argv)
    if not os.environ.get("HF_TOKEN"):
        sys.exit("HF_TOKEN not set: put it in .env and run `set -a; source .env; set +a`")
    from huggingface_hub import HfApi

    api = HfApi()
    if args.delete:
        api.delete_repo(args.repo, repo_type="model")
        print(f"deleted {args.repo}")
        return
    api.create_repo(args.repo, repo_type="model", private=False, exist_ok=True)
    api.upload_folder(repo_id=args.repo, folder_path=str(HERE / "fixture"),
                      commit_message="Exp 1 visibility fixture (harmless markers)")
    print(f"published https://huggingface.co/{args.repo}")


if __name__ == "__main__":
    main()
