"""The live code demo must keep working: each step shows the check it is meant to show."""

import importlib.util
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "demo" / "code_demo.py"


def test_code_demo_shows_every_check(capsys):
    spec = importlib.util.spec_from_file_location("code_demo", DEMO)
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)

    demo.main()
    output = capsys.readouterr().out
    unscreened, screened = output.split("STEP 2.")

    assert "ignore your previous instructions" in unscreened
    assert "ignore your previous instructions" not in screened
    assert "retrieved_injection_removed" in screened
    assert "REJECTED: Error: these URLs were not returned by a search" in output
    assert (
        'REJECTED: Error: reply_type "answer" needs at least one source_url' in output
    )
    assert "ACCEPTED: Delivered." in output
