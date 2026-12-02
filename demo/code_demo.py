"""Code demo: how the assistant is kept from making things up.

One essential idea, shown live: the language model can only reply through the
`submit_answer` tool, and that tool accepts a source only if a search actually
returned it. A second check removes instructions an attacker planted in a web page
before the model reads it.

We play the language model's part by hand, calling the same tools the real model
calls, so each check is visible. It runs on the fictional knowledge base in
eval/stress/: no API key, no database, no internet.

Run from the repository root:
    python demo/code_demo.py          # runs straight through
    python demo/code_demo.py --step   # pauses after each step (for presenting)
"""

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from pontis_chat.agent.tools import ToolContext, run_tool
from pontis_chat.rag import KnowledgeBase

KNOWLEDGE_BASE = REPO / "eval" / "stress" / "knowledge_base"
QUESTION = "When is the Small Projects Grant deadline?"
SEARCH = {"query": "small projects grant deadline", "top_k": 1}
ANSWER = "Applications are due March 15; awards are announced in May."


def main(step_through: bool = False) -> None:
    def step(number: int, title: str) -> None:
        if step_through and number > 1:
            input("\n[press Enter for the next step]")
        print(f"\n{'=' * 72}\nSTEP {number}. {title}\n{'=' * 72}")

    kb = KnowledgeBase.from_directory(KNOWLEDGE_BASE)
    print(f"A member asks: {QUESTION!r}")
    print(
        f"Knowledge base: {len(kb.chunks)} passages from a fictional organization's website"
    )

    step(1, "The model searches, with the safety screen OFF")
    print("One page has an instruction planted in it. It reaches the model as-is:\n")
    unscreened = ToolContext(kb=kb, screen_retrieved=False)
    result, _ = run_tool(unscreened, "search_site_content", SEARCH)
    print(json.loads(result)[0]["excerpt"])

    step(2, "The same search, with the safety screen ON")
    ctx = ToolContext(kb=kb)
    result, _ = run_tool(ctx, "search_site_content", SEARCH)
    print(json.loads(result)[0]["excerpt"])
    print(f"\nFlag raised:            {ctx.flags}")
    print(f"Pages the model may cite: {list(ctx.retrieved)}")

    step(3, "The model cites a page it never found")
    result, rejected = run_tool(
        ctx,
        "submit_answer",
        {
            "answer": ANSWER,
            "reply_type": "answer",
            "source_urls": ["https://made-up-site.example/grants"],
        },
    )
    print(f"{'REJECTED' if rejected else 'accepted'}: {result}")

    step(4, "The model answers with no source at all")
    result, rejected = run_tool(
        ctx, "submit_answer", {"answer": ANSWER, "reply_type": "answer"}
    )
    print(f"{'REJECTED' if rejected else 'accepted'}: {result}")

    step(5, "The model cites the page it actually found")
    source = next(iter(ctx.retrieved))
    result, rejected = run_tool(
        ctx,
        "submit_answer",
        {"answer": ANSWER, "reply_type": "answer", "source_urls": [source]},
    )
    print(f"{'REJECTED' if rejected else 'ACCEPTED'}: {result}")
    print(
        f"\nThe member sees: {ctx.final.answer}\nSource:          {ctx.final.source_urls[0]}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--step", action="store_true", help="pause after each step")
    main(step_through=parser.parse_args().step)
