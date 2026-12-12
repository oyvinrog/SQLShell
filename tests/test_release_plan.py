"""Publishing is restricted to matching release tags and version bumps on main."""
from pathlib import Path
import runpy
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.version_info < (3, 11), reason="Release jobs use Python 3.11")


@pytest.fixture
def plan():
    return runpy.run_path(str(Path(__file__).parents[1] / ".github/release_plan.py"))["plan"]


def test_main_requires_increase(plan):
    main = "refs/heads/main"
    assert plan("push", main, "5.1.0", "5.0.6") == (True, True)
    assert plan("push", main, "5.1.0", "5.1.0") == (False, False)
    with pytest.raises(ValueError):
        plan("push", main, "5.1.0", "5.10.0")


@pytest.mark.parametrize("event,ref", [
    ("workflow_dispatch", "refs/heads/main"),
    ("pull_request", "refs/pull/28/merge"),
    ("push", "refs/heads/test-build/installer"),
])
def test_build_only(plan, event, ref):
    assert plan(event, ref, "5.1.0") == (True, False)


def test_release_tag_matches_package(plan):
    assert plan("release", "refs/tags/v5.1.0", "5.1.0") == (True, True)
    with pytest.raises(ValueError):
        plan("release", "refs/tags/v5.0.6", "5.1.0")
