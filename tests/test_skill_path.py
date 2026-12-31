"""Resolve the skill before choosing or initializing a project."""

import json
from pathlib import Path

from buildsaga import __main__ as cli


def test_skill_path_without_git(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "")
    decoy = tmp_path / "skills/buildsaga/SKILL.md"
    decoy.parent.mkdir(parents=True)
    decoy.write_text("unrelated project")

    assert cli.main(["skill"]) == 0
    path = Path(capsys.readouterr().out.strip())
    assert path.is_absolute() and path.is_file() and path != decoy
    assert path.parts[-3:] == ("skills", "buildsaga", "SKILL.md")
    assert (path.parent / "agents/openai.yaml").is_file()
    for guide in ("delivery", "discovery", "review", "blog", "transfer"):
        assert (path.parent / "references" / f"{guide}.md").is_file()
    assert cli.main(["--json", "-C", "missing", "skill"]) == 0
    assert json.loads(capsys.readouterr().out) == {"path": str(path)}
    assert list(tmp_path.iterdir()) == [tmp_path / "skills"]


def test_skill_path_in_distribution(tmp_path, monkeypatch, capsys):
    package = tmp_path / "site-packages/buildsaga"
    monkeypatch.setattr(cli, "__file__", str(package / "__main__.py"))
    path = package / "skills/buildsaga/SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("bundled skill")
    assert cli.main(["skill"]) == 0
    assert capsys.readouterr().out == f"{path.resolve()}\n"

    path.unlink()
    assert cli.main(["--json", "skill"]) == 2
    assert "SKILL.md" in json.loads(capsys.readouterr().out)["error"]
