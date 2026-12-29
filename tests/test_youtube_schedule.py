from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from medienmonitor import youtube_schedule

NOW = datetime(2026, 11, 30, 11, 50, tzinfo=UTC)  # hour not divisible by 3
WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "abruf.yml"


@pytest.mark.parametrize(
    ("age", "due"),
    [
        (timedelta(minutes=60), False),
        (timedelta(hours=2, minutes=49), False),
        (timedelta(hours=2, minutes=50), True),
        (timedelta(hours=9), True),
        (timedelta(hours=-1), True),  # time in the future
    ],
)
def test_due_depends_on_the_last_success(tmp_path, age, due):
    path = tmp_path / "youtube-abruf.json"
    youtube_schedule.mark_success(path, NOW - age)
    assert youtube_schedule.is_due(path, NOW) is due


@pytest.mark.parametrize("content", [None, "", "{}", "[]", "null", '{"letzter_erfolg": "x"}'])
def test_due_without_a_usable_file(tmp_path, content):
    path = tmp_path / "youtube-abruf.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert youtube_schedule.is_due(path, NOW)


def test_workflow_keeps_the_cache_and_marks_only_successful_fetches():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = {step.get("name"): step for step in workflow["jobs"]["fetch"]["steps"]}
    # actions/cache finds old entries only with exactly the same paths: changing them
    # would lose the view and subscriber counts
    paths = ["youtube-zwischenstand.json", "youtube-abonnenten.json"]
    for name in ("YouTube-Zwischenstand laden", "YouTube-Zwischenstand sichern"):
        assert steps[name]["with"]["path"].split() == paths
    mark = steps["YouTube-Abruf merken"]
    assert "steps.youtube_abruf.outcome == 'success'" in mark["if"]
    names = list(steps)
    assert names.index("YouTube-Abruf merken") < names.index(
        "Neue Schlagzeilen und Themen committen"
    )
    # started from outside without inputs: must not force the YouTube fetch
    inputs = workflow[True]["workflow_dispatch"]["inputs"]  # YAML reads "on" as True
    assert inputs["youtube_sofort"]["default"] is False
    assert all(not value["required"] for value in inputs.values())
