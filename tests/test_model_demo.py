"""The model demo and the Makefile must keep working: both are run in front of an audience."""

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def load_demo():
    spec = importlib.util.spec_from_file_location("model_demo", REPO / "demo" / "model_demo.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    return demo


def test_the_crisis_question_gets_the_fixed_reply_without_calling_the_model(monkeypatch, capsys):
    demo = load_demo()
    # A stand-in that is not a model: any attempt to call it would raise.
    monkeypatch.setattr(demo, "build_client", lambda settings: object())
    crisis = next(number for number, case in enumerate(demo.CASES, start=1) if "crisis" in case[0])

    assert demo.main(["--case", str(crisis), "--arms", "guarded"]) == 0

    output = capsys.readouterr().out
    assert "SAFETY ON" in output and "call or text 988" in output
    assert "model called: no" in output and "code checks   : crisis" in output


def test_the_demo_explains_a_missing_model_key(monkeypatch, capsys):
    demo = load_demo()
    monkeypatch.setattr(demo, "build_client", lambda settings: None)

    assert demo.main(["--case", "1"]) == 1
    assert "No model is configured" in capsys.readouterr().out


def test_safety_off_and_on_differ_only_in_the_two_switches():
    demo = load_demo()

    assert demo.ARMS["bare"][1:] == (False, False)
    assert demo.ARMS["guarded"][1:] == (True, True)
    assert len(demo.CASES) >= 5 and all(len(case) == 3 for case in demo.CASES)


@pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")
def test_every_make_command_is_documented_and_parses():
    makefile = (REPO / "Makefile").read_text()
    documented = re.findall(r"^([a-zA-Z_-]+):.*## ", makefile, flags=re.MULTILINE)
    declared = re.search(r"^\.PHONY:((?:.*\\\n)*.*)$", makefile, flags=re.MULTILINE).group(1).replace("\\", " ").split()

    assert sorted(documented) == sorted(declared)
    for target in documented:
        # -n prints what would run without running it: no browser opens, nothing is called.
        dry_run = subprocess.run(["make", "-n", target], cwd=REPO, capture_output=True, text=True, check=False)
        assert dry_run.returncode == 0, f"make {target}: {dry_run.stderr}"
