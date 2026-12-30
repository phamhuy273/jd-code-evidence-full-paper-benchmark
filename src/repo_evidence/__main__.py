"""Run with python -m repo_evidence MANIFEST --tool TOOL --output FILE."""

import argparse
import json
from pathlib import Path

from .corpus.manifest import load_manifest
from .runner import records
from .tools.embedding import check_embedding_fingerprint, embedding_fingerprint
from .tools.llm import PROMPTS
from .tools.retrieval import Bm25, Embedding, RetrievalLlm
from .tools.vector_cache import VectorCache


def main():
    parser = argparse.ArgumentParser(description="Ask tools which operations a repository implements.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--tool", action="append", required=True, help="bm25, embedding or llm:MODEL; repeatable")
    parser.add_argument("--output", type=Path, required=True, help="new JSON Lines file")
    parser.add_argument("--checkout-root", type=Path, default=Path("data"))
    parser.add_argument("--cache", type=Path, default=Path("data/08-cache/vectors.sqlite"))
    parser.add_argument("--bm25-threshold", type=float, help="required for bm25; choose it on development data")
    parser.add_argument("--cosine-threshold", type=float, default=0.35, help="choose it on development data")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--prompt", choices=PROMPTS, default="neutral")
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
        elif kind == "llm" and model:
            tools[name] = RetrievalLlm(model, search, args.prompt, args.temperature)
        else:
            parser.error(f"unknown tool: {name}")

    fingerprint = None
    if set(tools) != {"bm25"}:
        fingerprint = embedding_fingerprint()
        if fingerprint is None:
            parser.error("BGE-M3 is not available through OLLAMA_URL")
        search.vectors = VectorCache(args.cache, fingerprint)
    manifest = load_manifest(args.manifest)
    settings = {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with args.output.open("x", encoding="utf-8") as file:
        file.write(json.dumps({"settings": settings, "embedding_fingerprint": fingerprint}, ensure_ascii=False) + "\n")
        for record in records(manifest, args.checkout_root, tools, args.repeat, args.code_only):
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
            count += 1
    check_embedding_fingerprint(fingerprint)
    print(f"Saved {count} answers to {args.output}")


if __name__ == "__main__":
    main()
