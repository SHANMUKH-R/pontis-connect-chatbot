"""Save the code demo's output for the presentation page to replay.

The code demo calls no model, so its output never changes unless the tools or the fictional pages
change. `tests/test_presentation.py` fails when this file is out of date.

    python3 presentation/build_recorded.py
"""

import contextlib
import importlib.util
import io
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "presentation" / "recorded" / "code-demo.json"


def code_demo_steps() -> dict:
    spec = importlib.util.spec_from_file_location("code_demo", REPO / "demo" / "code_demo.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        demo.main()
    intro, *blocks = re.split(r"\n=+\nSTEP (\d+)\. (.+)\n=+\n", captured.getvalue())
    steps = [
        {"number": int(number), "title": title, "text": text.strip("\n")}
        for number, title, text in zip(blocks[0::3], blocks[1::3], blocks[2::3], strict=True)
    ]
    return {"intro": intro.strip("\n"), "steps": steps}


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(code_demo_steps(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO)}")
