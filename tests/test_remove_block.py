"""remove_block.py: the three cases it was built from. A refusal leaves the file byte-identical (the file is compared, not the exit code alone)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "core" / "remove_block.py"
BLOCK = "<!-- flow-core tier 0 begin -->\n@~/.flow-core/identity.md\n<!-- flow-core tier 0 end -->\n"


def run(path: Path):
    return subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)


def test_clean_block_removed_only_the_block(tmp_path):
    p = tmp_path / "CLAUDE.md"
    p.write_text("# mine\nkeep me\n" + BLOCK + "after\n")
    cp = run(p)
    assert cp.returncode == 0 and p.read_text() == "# mine\nkeep me\nafter\n"
    assert (tmp_path / "CLAUDE.md.flow-core-backup").read_text() == "# mine\nkeep me\n" + BLOCK + "after\n"
    assert not (tmp_path / "CLAUDE.md.flow-core-tmp").exists()


def test_install_then_remove_restores_the_file_and_a_symlink_stays(tmp_path):
    seed = (ROOT / "seed" / "tier0" / "CLAUDE.block.md").read_text()
    real = tmp_path / "real.md"
    real.write_text("# mine\n" + seed)                       # what `cat block >> CLAUDE.md` makes
    link = tmp_path / "CLAUDE.md"
    link.symlink_to(real)
    assert run(link).returncode == 0 and link.is_symlink() and real.read_text() == "# mine\n"


def test_end_before_begin_refused_untouched(tmp_path):
    p = tmp_path / "CLAUDE.md"
    text = "# mine\n<!-- flow-core tier 0 end -->\nmid\n<!-- flow-core tier 0 begin -->\nafter\n"
    p.write_bytes(text.encode())
    cp = run(p)
    assert cp.returncode == 2 and p.read_bytes() == text.encode() and "before" in cp.stderr
    assert not (tmp_path / "CLAUDE.md.flow-core-backup").exists()


def test_marker_text_in_prose_refused_untouched(tmp_path):
    p = tmp_path / "CLAUDE.md"
    text = "# mine\nthe flow-core tier 0 begin marker is how I find it\n" + BLOCK
    p.write_bytes(text.encode())
    cp = run(p)
    assert cp.returncode == 2 and p.read_bytes() == text.encode()


def test_no_block_missing_file_and_a_duplicate_pair_change_nothing(tmp_path):
    p = tmp_path / "CLAUDE.md"
    p.write_text("# mine\n")
    assert run(p).returncode == 0 and p.read_text() == "# mine\n"            # no block: the block is gone, so 0 (and no backup)
    assert not (tmp_path / "CLAUDE.md.flow-core-backup").exists()
    assert run(tmp_path / "nope.md").returncode == 0                           # no file: nothing to remove, 0
    assert run(tmp_path).returncode == 3                                       # a directory cannot be read: 3, never 0
    p.write_text(BLOCK + "x\n" + BLOCK)
    assert run(p).returncode == 2 and p.read_text() == BLOCK + "x\n" + BLOCK


def test_mode_kept_crlf_handled_and_an_indented_marker_refused(tmp_path):
    p = tmp_path / "CLAUDE.md"
    p.write_bytes(b"# mine\r\n" + BLOCK.replace("\n", "\r\n").encode() + b"after\r\n")
    p.chmod(0o600)
    assert run(p).returncode == 0 and p.read_bytes() == b"# mine\r\nafter\r\n"
    assert (p.stat().st_mode & 0o777) == 0o600 and ((tmp_path / "CLAUDE.md.flow-core-backup").stat().st_mode & 0o777) == 0o600
    q = tmp_path / "Q.md"
    text = "```\n    <!-- flow-core tier 0 begin -->\n```\nreal\n<!-- flow-core tier 0 end -->\n"
    q.write_text(text)
    assert run(q).returncode == 2 and q.read_text() == text
