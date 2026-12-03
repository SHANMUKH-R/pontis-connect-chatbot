"""The presentation page is shown live, so the files it loads are checked here."""

import importlib.util
import json
import re
from pathlib import Path

from pontis_chat.demo import CASES
from pontis_chat.demo.extra_cases import SEARCH_CASES, SPANISH_CASES

REPO = Path(__file__).resolve().parents[1]
SITE = REPO / "presentation"
RUN_KEYS = {"answer", "reply_type", "status", "seconds", "model_called", "checks", "sources"}


def test_the_saved_code_demo_matches_the_code_demo():
    spec = importlib.util.spec_from_file_location("build_recorded", SITE / "build_recorded.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)

    saved = json.loads((SITE / "recorded" / "code-demo.json").read_text(encoding="utf-8"))
    assert saved == builder.code_demo_steps(), "run: python3 presentation/build_recorded.py"


def test_each_recording_has_both_replies_for_every_question():
    for name in ("model-haiku", "model-small"):
        recording = json.loads((SITE / "recorded" / f"{name}.json").read_text(encoding="utf-8"))

        assert recording["model"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", recording["recorded"])
        assert [case["question"] for case in recording["cases"]] == [question for _, question, _ in CASES]
        for case in recording["cases"]:
            for arm in ("bare", "guarded"):
                assert RUN_KEYS <= case["runs"][arm].keys(), f"{name}, question {case['number']}, {arm}"


def test_the_spanish_recording_has_both_replies_for_every_spanish_question():
    recording = json.loads((SITE / "recorded" / "model-spanish.json").read_text(encoding="utf-8"))

    assert [case["question"] for case in recording["cases"]] == [question for _, question, _ in SPANISH_CASES]
    for case in recording["cases"]:
        for arm in ("bare", "guarded"):
            assert RUN_KEYS <= case["runs"][arm].keys(), f"question {case['number']}, {arm}"
    # With safety on, every reply the model wrote carries the Spanish under the English.
    guarded = [case["runs"]["guarded"] for case in recording["cases"]]
    assert all("En español:" in run["answer"] for run in guarded)


def test_the_search_recording_covers_every_search_question():
    recording = json.loads((SITE / "recorded" / "search-demo.json").read_text(encoding="utf-8"))

    assert [(case["question"], case["right"]) for case in recording["cases"]] == [(q, right) for q, right, _ in SEARCH_CASES]
    for case in recording["cases"]:
        for page in case["keyword"] + case["merged"]:
            assert {"title", "url", "found_by", "right"} <= page.keys()
    # The point of the demo: at least one question that only the meaning search answers.
    assert any(not any(p["right"] for p in c["keyword"]) and any(p["right"] for p in c["merged"]) for c in recording["cases"])


def test_every_file_the_page_imports_is_there():
    pages = [SITE / "app.mjs", *sorted((SITE / "lib").glob("*.mjs"))]
    for page in pages:
        for target in re.findall(r"from '(\.[^']+)'", page.read_text(encoding="utf-8")):
            assert (page.parent / target).is_file(), f"{page.name} imports {target}"
    html = (SITE / "index.html").read_text(encoding="utf-8")
    for target in re.findall(r'(?:href|src)="([^"#:]+)"', html):
        assert (SITE / target).is_file(), f"index.html loads {target}"
    assert (SITE / "vendor" / "sesama-ui" / "LICENSE").is_file() and (SITE / "vendor" / "sesama-ui" / "NOTICE").is_file()


def test_every_command_on_a_slide_is_one_the_terminal_knows():
    slides = (SITE / "lib" / "slides.mjs").read_text(encoding="utf-8")
    terminal = (SITE / "lib" / "terminal.mjs").read_text(encoding="utf-8")
    makefile = (REPO / "Makefile").read_text(encoding="utf-8")
    commands = re.findall(r"command: '([^']+)'", slides)

    assert len(commands) >= 10
    for command in commands:
        target = command.split()[1]
        assert f"'make {target}'" in terminal, f"the terminal does not handle: {command}"
        assert re.search(rf"^{re.escape(target)}:", makefile, flags=re.MULTILINE), f"no such make command: {command}"


def test_replies_reach_the_screen_as_text_never_as_markup():
    terminal = (SITE / "lib" / "terminal.mjs").read_text(encoding="utf-8")

    # The only markup the terminal writes is its own frame, once, in the constructor.
    assert terminal.count("innerHTML") == 1 and "insertAdjacentHTML" not in terminal
