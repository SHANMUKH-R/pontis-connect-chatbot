"""Search demo: the same questions through keyword search, then keyword and meaning together.

No language model answers anything here. It shows only which pages a search returns, which is the
one thing meaning search changes: a question worded differently from the page ("borrow a ladder"
against "tool lending library") finds nothing by keyword and the right page by meaning.

It runs on the fictional website in src/pontis_chat/demo/. It needs an embedding model on this
computer: start Ollama and run `ollama pull bge-m3` once. Nothing leaves the computer.

Run from the repository root:
    uv run python demo/search_demo.py --step     # pauses after each question (for presenting)
    uv run python demo/search_demo.py --case 2   # one question only
"""

import argparse
import json
import sys
import textwrap
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from pontis_chat.demo import KNOWLEDGE_BASE
from pontis_chat.demo.extra_cases import SEARCH_CASES
from pontis_chat.rag import KnowledgeBase
from pontis_chat.rag.meaning import (
    EmbeddingUnavailable,
    MeaningIndex,
    openai_compatible_embedder,
)

WIDTH = 96
MODEL = "bge-m3"
BASE_URL = "http://localhost:11434/v1"


def pages(hits, right: str | None) -> list[dict]:
    return [{"title": hit.chunk.title, "url": hit.chunk.url, "found_by": hit.found_by, "right": hit.chunk.url == right} for hit in hits]


def show(label: str, found: list[dict], right: str | None) -> None:
    print(f"\n--- {label} " + "-" * (WIDTH - len(label) - 5))
    if not found:
        print("  no pages returned")
    for rank, page in enumerate(found, start=1):
        mark = "  <- the page that answers it" if page["right"] else ""
        print(f"  {rank}. {page['title']}  (found by: {page['found_by']}){mark}")
    if right:
        print(f"  right page returned: {'YES' if any(page['right'] for page in found) else 'NO'}")
    else:
        print(f"  the website has no answer: {'nothing returned, as it should be' if not found else 'pages returned anyway'}")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--step", action="store_true", help="pause after each question")
    parser.add_argument("--case", type=int, choices=range(1, len(SEARCH_CASES) + 1), help="run one question only")
    parser.add_argument("--json", metavar="FILE", help="also save the results to FILE, for the presentation page to replay")
    args = parser.parse_args(arguments)

    kb = KnowledgeBase.from_directory(KNOWLEDGE_BASE)
    try:
        index = MeaningIndex.build(kb.site.chunks, openai_compatible_embedder(BASE_URL, MODEL))
    except EmbeddingUnavailable:
        print(f"No embedding model answered at {BASE_URL}. Start Ollama and run `ollama pull {MODEL}`, then run again.")
        return 1
    print(f"Embedding model: {MODEL}, on this computer   Knowledge base: {len(kb.site.chunks)} passages from a fictional website")

    cases = [SEARCH_CASES[args.case - 1]] if args.case else SEARCH_CASES
    record = {"recorded": date.today().isoformat(), "model": MODEL, "cases": []}
    for number, (question, right, watch) in enumerate(cases, start=args.case or 1):
        print(f"\n{'=' * WIDTH}\n{number}. \"{question}\"\n{'=' * WIDTH}")
        print(textwrap.fill(f"Watch for: {watch}", width=WIDTH))
        kb.use_meaning_search(index, "off")
        by_keyword = pages(kb.search_site(question, 3), right)
        kb.use_meaning_search(index, "merged")
        merged = pages(kb.search_site(question, 3), right)
        show("KEYWORD SEARCH", by_keyword, right)
        show("KEYWORD + MEANING", merged, right)
        record["cases"].append({"number": number, "question": question, "right": right, "watch": watch, "keyword": by_keyword, "merged": merged})
        if args.step and (question, right, watch) != cases[-1]:
            input("\n[press Enter for the next question]")
    if args.json:
        Path(args.json).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nSaved to {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
