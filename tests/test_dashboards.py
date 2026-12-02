import json
import subprocess
import sys
from pathlib import Path

MONITORING = Path(__file__).resolve().parents[1] / "monitoring" / "grafana"
NAMES = ("pontis-metrics.json", "pontis-logs.json")


def build(folder: Path, *flags: str) -> None:
    subprocess.run([sys.executable, str(MONITORING / "build_dashboards.py"), str(folder), *flags], check=True, capture_output=True)


def test_the_committed_dashboards_match_the_builder(tmp_path):
    build(tmp_path / "local")
    build(tmp_path / "hosted", "--for-import")

    for name in NAMES:
        assert (tmp_path / "local" / name).read_text() == (MONITORING / "dashboards" / name).read_text()
        assert (tmp_path / "hosted" / name).read_text() == (MONITORING / "hosted" / name).read_text()


def test_the_hosted_copies_ask_for_a_data_source_instead_of_naming_the_local_one():
    for name, wanted in zip(NAMES, ("DS_PROMETHEUS", "DS_LOKI")):
        dashboard = json.loads((MONITORING / "hosted" / name).read_text())

        assert [item["name"] for item in dashboard["__inputs"]] == [wanted]
        used = {panel["datasource"]["uid"] for panel in dashboard["panels"]}
        used |= {target["datasource"]["uid"] for panel in dashboard["panels"] for target in panel["targets"]}
        assert used == {f"${{{wanted}}}"}
