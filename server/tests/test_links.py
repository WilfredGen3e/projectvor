"""The commands in ~/.local/bin are made again after an update, and dangling links of an old name are removed."""

from vor_mcp import links


def make_repo(tmp_path):
    repo, venv = tmp_path / "repo", tmp_path / "venv"
    (repo / "server").mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "server" / "pyproject.toml").write_text('[project]\nname = "x"\n[project.scripts]\nvor = "a:b"\nvor-hook = "a:c"\n')
    for name in ("vor-night", "vor-notification", "get-vor.sh"):
        (repo / "scripts" / name).write_text("#!/bin/sh\n")
    venv.mkdir()
    for name in ("vor", "vor-hook"):
        (venv / name).write_text("#!/bin/sh\n")
    return repo, venv


def test_all_commands_are_linked_and_the_installer_script_is_not(tmp_path):
    repo, venv = make_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    done = links.ensure(repo, bin_dir, venv)
    assert sorted(p.name for p in bin_dir.iterdir()) == ["vor", "vor-hook", "vor-night", "vor-notification"]
    assert len(done) == 4 and (bin_dir / "vor-night").resolve() == (repo / "scripts" / "vor-night").resolve()
    assert links.ensure(repo, bin_dir, venv) == []          # a second time nothing changes


def test_a_dangling_link_of_an_old_name_is_removed_but_other_files_stay(tmp_path):
    repo, venv = make_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "vor-nacht").symlink_to(repo / "scripts" / "vor-nacht")       # the script is gone
    (bin_dir / "vor-other").symlink_to(tmp_path / "elsewhere" / "vor-other")  # not ours: stays
    (bin_dir / "vor-mine").write_text("my own file")
    done = links.ensure(repo, bin_dir, venv)
    assert "removed vor-nacht (old name)" in done
    assert not (bin_dir / "vor-nacht").is_symlink() and (bin_dir / "vor-other").is_symlink() and (bin_dir / "vor-mine").exists()


def test_a_wrong_link_is_repaired(tmp_path):
    repo, venv = make_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "vor-night").symlink_to(tmp_path / "old-place")
    links.ensure(repo, bin_dir, venv)
    assert (bin_dir / "vor-night").resolve() == (repo / "scripts" / "vor-night").resolve()
