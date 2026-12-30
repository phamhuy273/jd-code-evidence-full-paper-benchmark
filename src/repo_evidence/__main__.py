"""Run with python -m repo_evidence MANIFEST --tool TOOL --output FILE."""

import argparse
import json
from pathlib import Path

from .corpus.manifest import load_manifest
from .runner import key, records
from .tools.agent import Agent
from .tools.embedding import check_embedding_fingerprint, embedding_fingerprint
from .tools.lines import LineCheck
from .tools.llm import Model
from .tools.retrieval import Bm25, Embedding, OracleLlm, RetrievalLlm
from .tools.vector_cache import VectorCache


# Ways A, B and C use the same retrieved excerpts.
ASKING = {
    "neutral": lambda model, search, args: RetrievalLlm(model, search),
    "strict": lambda model, search, args: RetrievalLlm(model, search, "strict"),
    "lines": lambda model, search, args: LineCheck(model, RetrievalLlm(model, search)),
    "oracle": lambda model, search, args: OracleLlm(model),
    "agent": lambda model, search, args: Agent(model, "neutral", args.agent_steps, args.agent_context),
}


def _finished(path, header):
    """Return the keys of saved answers, after dropping a last line that was cut off."""
    raw = path.read_bytes()
    whole = raw[:raw.rfind(b"\n") + 1]
    first, *rows = whole.decode().splitlines() or ["{}"]
    if json.loads(first) != header:
        raise ValueError(f"{path} was made with other settings.")
    if whole != raw:
        path.write_bytes(whole)
    return {key(json.loads(row)) for row in rows}


def main():
    parser = argparse.ArgumentParser(description="Ask tools which operations a repository implements.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--tool", action="append", required=True, 
                        help="bm25, embedding, or neutral:, strict:, lines:, oracle:, agent: and a model name; repeatable")
    parser.add_argument("--output", type=Path, required=True, help="new JSON Lines file")
    parser.add_argument("--resume", action="store_true", help="continue an interrupted output file")
    parser.add_argument("--checkout-root", type=Path, default=Path("data"))
    parser.add_argument("--cache", type=Path, default=Path("data/08-cache/vectors.sqlite"))
    parser.add_argument("--bm25-threshold", type=float, help="required for bm25; choose it on development data")
    parser.add_argument("--cosine-threshold", type=float, default=0.35, help="choose it on development data")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--seed", type=int, default=2027, help="order of the questions")
    parser.add_argument("--agent-steps", type=int, default=20)
    parser.add_argument("--agent-context", type=int, default=16384, help="tokens that the agent can hold")
    parser.add_argument("--temperature", type=float, default=0.0, help="repeated runs differ only above zero")
    parser.add_argument("--code-only", action="store_true", help="hide documentation and configuration files")
    args = parser.parse_args()
    if args.top_k < 1 or args.repeat < 1:
        parser.error("--top-k and --repeat must be positive")

    search = Embedding(args.cosine_threshold, args.top_k)
    tools = {}
    for name in args.tool:
        kind, _, model = name.partition(":")
        if name == "bm25":
            if args.bm25_threshold is None:
                parser.error("bm25 needs --bm25-threshold")
            tools[name] = Bm25(args.bm25_threshold, args.top_k)
        elif name == "embedding":
            tools[name] = search
        elif kind in ASKING and model:
            tools[name] = ASKING[kind](Model(model, args.temperature), search, args)
        else:
            parser.error(f"unknown tool: {name}")

    fingerprint = None
    if any(name.partition(":")[0] in ("embedding", "neutral", "strict", "lines") for name in tools):
        fingerprint = embedding_fingerprint()
        if fingerprint is None:
            parser.error("BGE-M3 is not available through OLLAMA_URL")
        search.vectors = VectorCache(args.cache, fingerprint)
    manifest = load_manifest(args.manifest)
    settings = {name: str(value) if isinstance(value, Path) else value for name, value in vars(args).items() if name != "resume"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    header = {"settings": settings, "embedding_fingerprint": fingerprint}
    done = ()
    if args.resume and args.output.exists():
        try:
            done = _finished(args.output, header)
        except ValueError as error:
            parser.error(str(error))
    with args.output.open("a" if done or args.resume else "x", encoding="utf-8") as file:
        if not file.tell():
            file.write(json.dumps(header, ensure_ascii=False) + "\n")
        for record in records(manifest, args.checkout_root, tools, args.repeat, args.code_only, args.seed, done):
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
            count += 1
    if fingerprint is not None:
        check_embedding_fingerprint(fingerprint)
    print(f"Saved {count} answers to {args.output}")


if __name__ == "__main__":
    main()
