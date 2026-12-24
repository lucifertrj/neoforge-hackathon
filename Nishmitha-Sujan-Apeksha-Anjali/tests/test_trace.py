import pytest

from rpa.models import Usage
from rpa.trace import Trace, load


def test_crash_still_leaves_a_trace(tmp_path):
    with pytest.raises(ZeroDivisionError), Trace("q", "agent", tmp_path) as t:
        with t.step("tool", "search_index", query="x") as s:
            s.usage = Usage(output_tokens=5)
        with t.step("model", "think"):
            1 / 0  # noqa: B018
    r = load(t.run_id, tmp_path)
    assert "ZeroDivisionError" in r.error and [s.kind for s in r.steps] == ["tool", "model"]
    assert r.steps[1].error and r.steps[0].usage.output_tokens == 5


@pytest.mark.parametrize("run_id", ["../../etc/passwd", "x", "20260101-000000-zzzzzzzz"])
def test_run_ids_cannot_reach_other_files(tmp_path, run_id):
    assert load(run_id, tmp_path) is None
