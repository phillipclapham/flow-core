"""Takes flow-core's tier-0 block out of a CLAUDE.md, or touches nothing.

  python3 remove_block.py <path to CLAUDE.md>

The block is the begin marker line, everything up to the end marker line, and both marker lines (and the blank line
the block file opens with). It is removed only when the file holds exactly one begin line and exactly one end line,
each a whole line, begin first, and the marker text appears nowhere else (not in prose, not twice). Exit codes:
  0  the block is gone: removed now, or there was no block or no file to begin with (so a chained `&& next` is safe)
  2  refused: the markers are not one whole begin line then one whole end line; the file is left byte-identical
  3  the file could not be read or written, or changed while this ran; nothing was replaced
Any other exit (a crash prints a traceback and exits 1) means the block may still be there.
A copy of the file is kept once as <path>.flow-core-backup; the new file is written beside the original (through a
symlink, if there is one) and moved into place. Standard library only, Python 3.8 or newer.
"""
import os
import sys
import tempfile

BEGIN = b"<!-- flow-core tier 0 begin -->"
END = b"<!-- flow-core tier 0 end -->"
BEGIN_TEXT = b"flow-core tier 0 begin"
END_TEXT = b"flow-core tier 0 end"


def remove(path):
    """Returns (code, message), codes as in the module docstring."""
    backup = path + ".flow-core-backup"                      # beside the name the person gave, as INSTALL.md says
    path = os.path.realpath(path)                            # a symlinked CLAUDE.md stays a symlink
    try:
        with open(path, "rb") as f:
            data = f.read()
            mode = os.fstat(f.fileno()).st_mode & 0o7777
    except FileNotFoundError:
        return 0, "no flow-core block: %s does not exist; nothing changed" % path
    except OSError as e:
        return 3, "cannot read %s: %s" % (path, e)
    lines = data.splitlines(keepends=True)
    begins = [i for i, ln in enumerate(lines) if ln.rstrip(b"\r\n") == BEGIN]
    ends = [i for i, ln in enumerate(lines) if ln.rstrip(b"\r\n") == END]
    if BEGIN_TEXT not in data and END_TEXT not in data:
        return 0, "no flow-core block in %s; nothing to remove, nothing changed" % path
    if data.count(BEGIN_TEXT) != 1 or data.count(END_TEXT) != 1 or len(begins) != 1 or len(ends) != 1:
        return 2, ("refused: %s needs exactly one begin line and one end line of the flow-core block, each on a line "
                   "of its own, and the marker text nowhere else (found %d begin and %d end mentions, %d and %d whole "
                   "lines); nothing was changed" % (path, data.count(BEGIN_TEXT), data.count(END_TEXT),
                                                    len(begins), len(ends)))
    if begins[0] > ends[0]:
        return 2, "refused: the end marker comes before the begin marker in %s; nothing was changed" % path
    start = begins[0]
    if start > 0 and not lines[start - 1].strip():           # the block file opens with a blank line: take that one too
        start -= 1
    kept = b"".join(lines[:start] + lines[ends[0] + 1:])
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=".flow-core-", dir=os.path.dirname(path))   # a fresh name, never a reused one
        with os.fdopen(fd, "wb") as f:
            f.write(kept)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        with open(path, "rb") as f:
            if f.read() != data:                             # saved by someone else since we read it: replace nothing
                os.remove(tmp)
                return 3, "%s changed while this ran; nothing was replaced, run it again" % path
        try:                                                 # the backup comes last: a refused run leaves none
            with open(backup, "xb") as b:                    # exclusive: an existing backup (even a link) is never touched
                try:
                    b.write(data)
                    b.flush()
                    os.fsync(b.fileno())
                except OSError:
                    os.remove(backup)                        # a torn backup is never kept
                    raise
            os.chmod(backup, mode)
        except FileExistsError:
            pass
        os.replace(tmp, path)
    except OSError as e:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)
        return 3, "cannot write %s: %s" % (path, e)
    return 0, "removed the flow-core block (%d lines) from %s" % (ends[0] - begins[0] + 1, path)


def main(argv):
    if len(argv) != 2:
        print("usage: remove_block.py <path to CLAUDE.md>", file=sys.stderr)
        return 2
    code, msg = remove(argv[1])
    print(msg, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
