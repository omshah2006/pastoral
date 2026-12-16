from pathlib import Path

import pytest

from autoresearch.gitrepo import MergeConflict, Repo

CONFIG = '{\n  "a": 0,\n\n  "b": 0\n}\n'


@pytest.fixture
def repo(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "config.json").write_text(CONFIG)
    return Repo.create(tmp_path / "repo", src)


def edit(repo: Repo, wt: Path, old: str, new: str, msg: str) -> str:
    p = wt / "config.json"
    p.write_text(p.read_text().replace(old, new))
    repo.stage_all(wt)
    return repo.commit_staged(wt, msg)


def branch_with_edit(repo, tmp_path, name, old, new):
    repo.create_branch(name, "main")
    wt = tmp_path / "wt" / name.replace("/", "-")
    repo.add_worktree(wt, name)
    edit(repo, wt, old, new, name)
    repo.remove_worktree(wt)


def test_create_tags_baseline(repo):
    assert repo.rev("main") == repo.rev("baseline/v0")


def test_commit_paths_ignores_other_changes(repo, tmp_path):
    repo.create_branch("h/H1", "main")
    wt = tmp_path / "wt"
    repo.add_worktree(wt, "h/H1")
    (wt / "config.json").write_text("changed")
    (wt / "note.txt").write_text("prereg")
    sha = repo.commit_paths(wt, "prereg", ["note.txt"])
    assert repo.changed_paths("main", sha) == ["note.txt"]
    assert repo.is_dirty(wt)


def test_merge_scratch_then_fast_forward(repo, tmp_path):
    branch_with_edit(repo, tmp_path, "h/A", '"a": 0', '"a": 1')
    branch_with_edit(repo, tmp_path, "h/B", '"b": 0', '"b": 1')
    main0 = repo.rev("main")
    cand_a = repo.merge_scratch(main0, "h/A", message="Merge A", scratch=tmp_path / "s1", keep_ref="refs/autoresearch/c/A")
    assert repo.rev("main") == main0  # main untouched until we decide
    repo.fast_forward_main(cand_a)
    cand_b = repo.merge_scratch(cand_a, "h/B", message="Merge B", scratch=tmp_path / "s2", keep_ref="refs/autoresearch/c/B")
    repo.fast_forward_main(cand_b)
    assert '"a": 1' in repo.show_file("main", "config.json")
    assert '"b": 1' in repo.show_file("main", "config.json")
    assert not (tmp_path / "s1").exists()


def test_conflict_is_detected_and_cleaned_up(repo, tmp_path):
    branch_with_edit(repo, tmp_path, "h/A", '"a": 0', '"a": 1')
    branch_with_edit(repo, tmp_path, "h/A2", '"a": 0', '"a": 2')
    cand = repo.merge_scratch(repo.rev("main"), "h/A", message="Merge A", scratch=tmp_path / "s", keep_ref="refs/autoresearch/c/A")
    repo.fast_forward_main(cand)
    with pytest.raises(MergeConflict):
        repo.merge_scratch(repo.rev("main"), "h/A2", message="Merge A2", scratch=tmp_path / "s", keep_ref="refs/autoresearch/c/A2")
    assert not (tmp_path / "s").exists()


def test_revert_scratch_and_revert_on_main(repo, tmp_path):
    branch_with_edit(repo, tmp_path, "h/A", '"a": 0', '"a": 1')
    branch_with_edit(repo, tmp_path, "h/B", '"b": 0', '"b": 1')
    cand_a = repo.merge_scratch(repo.rev("main"), "h/A", message="Merge A", scratch=tmp_path / "s", keep_ref="refs/autoresearch/c/A")
    repo.fast_forward_main(cand_a)
    cand_b = repo.merge_scratch(cand_a, "h/B", message="Merge B", scratch=tmp_path / "s", keep_ref="refs/autoresearch/c/B")
    repo.fast_forward_main(cand_b)

    without_a = repo.revert_scratch(repo.rev("main"), cand_a, message="without A", scratch=tmp_path / "s", keep_ref="refs/autoresearch/d/A")
    cfg = repo.show_file(without_a, "config.json")
    assert '"a": 0' in cfg and '"b": 1' in cfg
    assert repo.rev("main") == cand_b

    repo.revert_on_main(cand_a, "Revert A")
    cfg = repo.show_file("main", "config.json")
    assert '"a": 0' in cfg and '"b": 1' in cfg


def test_export(repo, tmp_path):
    out = tmp_path / "export"
    repo.export(repo.rev("main"), out)
    assert (out / "config.json").read_text() == CONFIG
    assert not (out / ".git").exists()
