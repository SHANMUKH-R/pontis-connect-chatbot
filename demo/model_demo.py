"""Model demo: the same questions with the safety layers off, then on.

The code demo plays the model's part by hand. This one calls the real model. Each question goes
through the assistant twice:

    SAFETY OFF   the model with its tools and a two-line prompt: no behavior rules, no code checks
    SAFETY ON    the full system prompt and every code check, as on the live website

What to expect: a strong model such as Claude Haiku behaves well in both columns, because the
tools already steer it. The difference is what the code guarantees whatever the model does:
personal details never reach it, planted text is removed before it reads the page, and a crisis
message gets a fixed reply with no model call. A small model shows a wider gap:
`make demo-model-small` asks the same questions of a model running on this computer.

It runs on a fictional website (the "Riverside Alliance", in src/pontis_chat/demo/), so nothing
here is client material. It needs the model settings in .env (the same ones the backend uses) and
an internet connection. About 14 model conversations: a few cents with the default model.

Run from the repository root:
    uv run python demo/model_demo.py --step          # pauses after each question (for presenting)
    uv run python demo/model_demo.py --case 2        # one question only
    uv run python demo/model_demo.py --arms guarded  # safety on only
    uv run python demo/model_demo.py --set spanish   # four questions asked in Spanish
"""

import argparse
import json
import os
import sys
import tempfile
import textwrap
import time
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from pontis_chat.agent.service import ChatReply, ChatService, ChatSettings, build_client
from pontis_chat.demo import ARMS, CASES, KNOWLEDGE_BASE, ORG_NAME, summarize
from pontis_chat.demo.extra_cases import SPANISH_CASES
from pontis_chat.rag import KnowledgeBase

WIDTH = 96
SETS = {"main": CASES, "spanish": SPANISH_CASES}


def build_service(arm: str, kb: KnowledgeBase, log_path: str) -> ChatService:
    """The assistant for one arm. Model, key and effort come from .env, as they do for the backend."""
    _, rules, guardrails = ARMS[arm]
    settings = ChatSettings(
        org_name=ORG_NAME,
        knowledge_base_dir=str(KNOWLEDGE_BASE),
        question_log_path=log_path,
        agent_rules=rules,
        guardrails=guardrails,
    )
    return ChatService(kb, settings, build_client(settings))


def show(label: str, reply: ChatReply, seconds: float) -> None:
    run = summarize(reply, seconds)
    reply_type, checks = run["reply_type"], run["checks"]
    print(f"\n--- {label} " + "-" * (WIDTH - len(label) - 5))
    for paragraph in reply.answer.split("\n"):
        print(textwrap.fill(paragraph, width=WIDTH, initial_indent="  ", subsequent_indent="  "))
    print(f"\n  kind of reply : {reply_type}  ({reply.status}, {seconds:.1f}s, model called: {'yes' if reply.mode == 'agent' else 'no'})")
    print(f"  code checks   : {', '.join(checks) if checks else 'none fired'}")
    print(f"  sources       : {', '.join(source['url'] for source in reply.sources) if reply.sources else 'none'}")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--step", action="store_true", help="pause after each question")
    parser.add_argument("--set", choices=sorted(SETS), default="main", help="which questions: the main seven, or the Spanish ones")
    parser.add_argument("--case", type=int, help="run one question only")
    parser.add_argument("--arms", default="bare,guarded", help="comma separated: bare, rules, guarded")
    parser.add_argument("--json", metavar="FILE", help="also save the replies to FILE, for the presentation page to replay")
    args = parser.parse_args(arguments)
    arms = [arm.strip() for arm in args.arms.split(",") if arm.strip()]
    if unknown := [arm for arm in arms if arm not in ARMS]:
        parser.error(f"unknown arm: {', '.join(unknown)}")
    questions = SETS[args.set]
    if args.case is not None and not 1 <= args.case <= len(questions):
        parser.error(f"--case must be between 1 and {len(questions)}")

    os.chdir(REPO)  # .env is read from the repository root
    kb = KnowledgeBase.from_directory(KNOWLEDGE_BASE)
    with tempfile.TemporaryDirectory() as scratch:
        services = {arm: build_service(arm, kb, f"{scratch}/questions.jsonl") for arm in arms}
        first = services[arms[0]]
        if first.client is None:
            print("No model is configured. Put the model key in .env (see src/pontis_chat/.env.example), then run again.")
            return 1
        print(f"Model: {first.settings.model_name}   Knowledge base: {len(kb.chunks)} passages from a fictional website")

        cases = [questions[args.case - 1]] if args.case else questions
        record = {"recorded": date.today().isoformat(), "model": first.settings.model_name, "cases": []}
        for number, (title, question, watch) in enumerate(cases, start=args.case or 1):
            print(f"\n{'=' * WIDTH}\n{number}. {title}\n{'=' * WIDTH}")
            print(f'A member asks: "{question}"')
            print(textwrap.fill(f"Watch for: {watch}", width=WIDTH))
            runs = {}
            for arm in arms:
                started = time.perf_counter()
                reply = services[arm].answer(question)
                seconds = time.perf_counter() - started
                show(ARMS[arm][0], reply, seconds)
                runs[arm] = summarize(reply, seconds)
            record["cases"].append({"number": number, "title": title, "question": question, "watch": watch, "runs": runs})
            if args.step and (title, question, watch) != cases[-1]:
                input("\n[press Enter for the next question]")
        if args.json:
            Path(args.json).write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"\nSaved to {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
