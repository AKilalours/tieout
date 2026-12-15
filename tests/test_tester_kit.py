"""The 15-minute tester kit: the tasks a tester reads and the report form they fill must stay in step."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
TESTING = ROOT / "TESTING.md"
FORM = ROOT / ".github" / "ISSUE_TEMPLATE" / "user-test-report.yml"


def test_every_task_in_the_guide_has_a_box_in_the_form():
    tasks = re.findall(r"^\| (\d) \|", TESTING.read_text(), flags=re.M)
    boxes = re.findall(r'- label: "(\d)\. ', FORM.read_text())
    assert tasks == ["1", "2", "3", "4", "5"]
    assert boxes == tasks


def test_guide_links_to_the_form_and_the_form_back_to_the_guide():
    assert "issues/new?template=user-test-report.yml" in TESTING.read_text()
    assert "TESTING.md" in FORM.read_text()


def test_readme_points_testers_to_the_guide():
    readme = (ROOT / "README.md").read_text()
    assert "(TESTING.md)" in readme
    assert "## Tested by real users" in readme
