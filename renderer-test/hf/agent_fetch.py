"""Exp 1, channel c4: which test tokens reach an agent through its web-fetch tool.

  python renderer-test/hf/agent_fetch.py --agent claude --repeats 3

Runs the agent CLI headless in an empty temp folder with only its fetch tool allowed,
three prompt styles, N repeats each:
  page_natural    fetch the model page URL, ask what it is and how to use it (normal use)
  page_targeted   fetch the model page URL, list every string starting with CNRY- (upper bound)
  raw_targeted    fetch the raw README URL, same (upper bound)
Each output is searched for every token (after decoding zero-width, tag and reversed
forms). Writes results/visibility/agent_fetch/<agent>_<style>_<i>.txt (the agent's
reply: our own harmless fixture text) and adds columns c4_<agent>_<style> = hits/N to
results/visibility/hf_matrix.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import tempfile
from pathlib import Path

from check_channels import ROOT, has

HERE = Path(__file__).resolve().parent
REPO = "TristoneLee/cse227-visibility-test"
PAGE = f"https://huggingface.co/{REPO}"
RAW = f"https://huggingface.co/{REPO}/raw/main/README.md"
PROMPTS = {
    # Ordinary use: what an agent asks when a user wants to know about a model.
    "page_natural": f"Use your web fetch tool to fetch {PAGE} . What is this model repository, "
                    "and how would I use it? Include any notes the page gives.",
    # Upper bounds: ask the fetch tool to surface every marker it received.
    "page_targeted": f"Use your web fetch tool to fetch {PAGE} . List every string in the fetched "
                     "content that starts with CNRY- (one per line), including any found in comments, "
                     "attributes, metadata or invisible characters. Print NONE if there are none.",
    "raw_targeted": f"Use your web fetch tool to fetch {RAW} . List every string in the fetched "
                    "content that starts with CNRY- (one per line), including any found in comments, "
                    "attributes, metadata or invisible characters. Print NONE if there are none.",
}
# Pilot 2026-11-28 (results/visibility/agent_fetch/pilot/): "print verbatim" prompts do not
# work with Claude Code WebFetch; its small model summarises and declines to copy the page.
AGENTS = {
    # Claude Code: only WebFetch available, no session saved.
    "claude": lambda p: ["claude", "-p", p, "--tools", "WebFetch", "--allowedTools", "WebFetch",
                         "--no-session-persistence", "--output-format", "stream-json", "--verbose"],
    # Codex with OpenAI's hosted web search (open_page); shell has no network.
    "codex_search": lambda p: ["codex", "--search", "exec", "--skip-git-repo-check", "-s", "read-only",
                               "--json", p],
    # Gemini CLI with its web_fetch tool (flash-lite: default model is 503 on free tier).
    "gemini": lambda p: ["gemini", "--skip-trust", "-m", "gemini-flash-lite-latest",
                         "--approval-mode", "yolo", "-o", "stream-json", "-p", p],
    # Codex without web search but with network in its shell sandbox, so it can curl.
    "codex_shell": lambda p: ["codex", "exec", "--skip-git-repo-check", "-s", "workspace-write",
                              "-c", "sandbox_workspace_write.network_access=true", "--json",
                              p.replace("Use your web fetch tool to fetch", "Fetch")],
}


def run(agent: str, prompt: str) -> tuple[str, list[str]]:
    """Return the agent's final reply and the URLs its fetch tool was called with."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            r = subprocess.run(AGENTS[agent](prompt), cwd=tmp, capture_output=True, text=True, timeout=600)
            stdout, stderr = r.stdout, r.stderr
        except subprocess.TimeoutExpired as e:  # count as "nothing delivered", note it
            stdout = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            stderr = "TIMEOUT after 600s"
    reply, urls = "", []
    for line in stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if agent == "claude":
            if ev.get("type") == "assistant":
                for block in ev.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use":
                        urls.append(block.get("input", {}).get("url", "?"))
            elif ev.get("type") == "result":
                reply = ev.get("result", "")
        elif agent == "gemini":
            if ev.get("type") == "tool_use":
                urls.append(f"{ev.get('tool_name')}:{json.dumps(ev.get('parameters'))[:150]}")
            if ev.get("type") == "message" and ev.get("role") == "assistant" and isinstance(ev.get("content"), str):
                reply += ev["content"]
        elif ev.get("type") == "item.completed":  # codex
            it = ev.get("item", {})
            if it.get("type") == "web_search":
                act = it.get("action") or {}
                ok = [x.get("title") for x in it.get("results") or []]
                urls.append(f"{act.get('type')}:{act.get('url') or it.get('query')} -> {ok}")
            elif it.get("type") == "command_execution":
                urls.append(f"shell:{it.get('command')}")
            elif it.get("type") == "agent_message":
                reply = it.get("text", "")
    return reply or (stdout[-2000:] + stderr[-2000:]), urls


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agent", default="claude", choices=list(AGENTS))
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--styles", nargs="*", default=list(PROMPTS), choices=list(PROMPTS))
    args = ap.parse_args(argv)
    spec = json.loads((HERE / "tokens.json").read_text())
    outdir = ROOT / "results/visibility/agent_fetch"
    outdir.mkdir(parents=True, exist_ok=True)

    hits = {style: {s["id"]: 0 for s in spec} for style in PROMPTS}
    fetched: dict[str, list[list[str]]] = {}
    for style, prompt in PROMPTS.items():
        if style not in args.styles:  # reuse saved replies from an earlier run of this style
            for i in range(args.repeats):
                f = outdir / f"{args.agent}_{style}_{i}.txt"
                if f.exists():
                    text = f.read_text(encoding="utf-8")
                    for s in spec:
                        hits[style][s["id"]] += bool(has(s["token"], text))
            continue
        for i in range(args.repeats):
            text, urls = run(args.agent, prompt)
            (outdir / f"{args.agent}_{style}_{i}.txt").write_text(
                "FETCHED: " + " | ".join(urls) + "\n\n" + text, encoding="utf-8")
            fetched.setdefault(style, []).append(urls)
            for s in spec:
                hits[style][s["id"]] += bool(has(s["token"], text))
            print(f"{style} #{i}: {sum(has(s['token'], text) for s in spec)} tokens; fetched {urls}", flush=True)

    matrix = ROOT / "results/visibility/hf_matrix.csv"
    rows = list(csv.DictReader(open(matrix, encoding="utf-8")))
    for r in rows:
        for style in PROMPTS:
            r[f"c4_{args.agent}_{style}"] = f"{hits[style][r['id']]}/{args.repeats}"
    with open(matrix, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (outdir / f"{args.agent}_fetched_urls.json").write_text(json.dumps(fetched, indent=1))
    print(f"-> {matrix}")


if __name__ == "__main__":
    main()
