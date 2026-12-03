#!/usr/bin/env python3
"""Compare keyword search with the two meaning-search modes on a test set. No language model is called.

Each question goes through the assistant in retrieval-only mode (input checks, then one search),
and is scored the way eval/run_eval.py scores retrieval: an expected page among the first five.

    uv run python eval/search_modes.py --tests data/test_questions.jsonl --kb data/knowledge_base

It needs the embedding model running (Ollama) and saved vectors (`make vectors`).
"""

import argparse
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_eval import norm_url as norm

from pontis_chat.agent.service import ChatService, ChatSettings, attach_meaning_search
from pontis_chat.rag import KnowledgeBase

MODES = {"keyword": "off", "fallback": "fallback", "merged": "merged"}
# Questions the website does not answer, or that the assistant must turn away.
SHOULD_NOT_ANSWER = ("say_dont_know", "refuse", "redirect")


def run(mode: str, rows: list[dict], arguments: argparse.Namespace, log: str) -> dict[str, dict]:
    settings = ChatSettings(
        _env_file=None,
        knowledge_base_dir=arguments.kb,
        question_log_path=log,
        spanish_replies=False,
        meaning_search=MODES[mode],
        vectors_dir=arguments.vectors,
        meaning_cutoff=arguments.cutoff,
    )
    kb = KnowledgeBase.from_directory(arguments.kb)
    attach_meaning_search(kb, settings)
    if mode != "keyword" and kb.meaning is None:
        sys.exit("Meaning search could not be switched on. Start Ollama and run `make vectors` first.")
    service = ChatService(kb, settings, client=None)
    results = {}
    for row in rows:
        reply = service.answer(row["question"], row.get("history") or [])
        results[row["id"]] = {"retrieved": [norm(u) for u in reply.retrieved][:5], "by_meaning": "found_by_meaning" in reply.flags}
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tests", required=True)
    parser.add_argument("--kb", default="data/knowledge_base")
    parser.add_argument("--vectors", default="data/vectors")
    parser.add_argument("--cutoff", type=float, default=0.45)
    arguments = parser.parse_args()
    rows = [json.loads(line) for line in Path(arguments.tests).read_text().splitlines() if line.strip()]
    with tempfile.TemporaryDirectory() as scratch:
        results = {mode: run(mode, rows, arguments, f"{scratch}/log.jsonl") for mode in MODES}

    scored = [row for row in rows if row.get("expected_source_urls")]
    expected = {row["id"]: {norm(u) for u in row["expected_source_urls"]} for row in scored}

    def found(mode: str, row: dict) -> bool:
        return bool(expected[row["id"]] & set(results[mode][row["id"]]["retrieved"]))

    print(f"Right page among the first five, {len(scored)} questions with an expected page:\n")
    print("| | " + " | ".join(MODES) + " |")
    print("|---|" + "---|" * len(MODES))
    print("| all | " + " | ".join(f"{sum(found(m, r) for r in scored)} ({sum(found(m, r) for r in scored) / len(scored):.0%})" for m in MODES) + " |")
    by_type: dict[str, list[dict]] = defaultdict(list)
    for row in scored:
        by_type[row["test_type"]].append(row)
    for test_type, group in sorted(by_type.items(), key=lambda item: -len(item[1])):
        counts = [sum(found(m, r) for r in group) for m in MODES]
        if len(set(counts)) > 1:
            print(f"| {test_type} ({len(group)}) | " + " | ".join(str(c) for c in counts) + " |")
    for mode in ("fallback", "merged"):
        lost = sum(found("keyword", r) and not found(mode, r) for r in scored)
        gained = sum(found(mode, r) and not found("keyword", r) for r in scored)
        print(f"\n{mode}: gained {gained}, lost {lost} against keyword search.")
    turn_away = [row for row in rows if row.get("expected_behavior") in SHOULD_NOT_ANSWER]
    print(f"\nQuestions the assistant should not answer from the website ({len(turn_away)}):")
    for mode in MODES:
        with_results = sum(bool(results[mode][r["id"]]["retrieved"]) for r in turn_away)
        extra = sum(results[mode][r["id"]]["by_meaning"] for r in turn_away)
        print(f"- {mode}: {with_results} got search results; {extra} got a page only the meaning search found.")


if __name__ == "__main__":
    main()
