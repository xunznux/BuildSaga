import json
import subprocess

from buildsaga.__main__ import main
from buildsaga import workflow


def test_progress_tracks_goal_changes_without_counting_stale_results(tmp_path, capsys):
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)

    def progress():
        assert main(["--json", "-C", str(root), "progress"]) == 0
        return json.loads(capsys.readouterr().out)

    assert progress()["timeline"] == []
    assert not (root / ".buildsaga").exists()
    tests = root / "test_import.py"
    tests.write_text("def test_pair(): pass\ndef test_complete(): pass\n")
    pair = "test_import.py::test_pair"
    workflow.make_plan(root, "保留两笔", [pair], "设计")
    first = workflow.check(root)
    assert progress()["verified"] == 1
    workflow.make_plan(root, "保留全部", [pair, "test_import.py::test_complete"], "复审", "可能缺 C")
    state = progress()
    assert state["verified"] == 0 and len(state["required"]) == 2
    assert [row["goal"] for row in state["timeline"]] == ["保留两笔", "保留全部"]
    assert state["timeline"][0]["run_id"] == first["run_id"]
    assert state["timeline"][1]["reason"] == "可能缺 C"
    assert main(["-C", str(root), "progress"]) == 0
    text = capsys.readouterr().out
    assert all(s in text for s in ["0/2", "保留两笔", "可能缺 C", "待验证"])
    workflow.check(root)
    assert progress()["verified"] == 2
    tests.write_text("")
    state = progress()
    assert state["verified"] == 0 and state["status"] == "stale"
    assert state["cases"][pair] == "passed"
