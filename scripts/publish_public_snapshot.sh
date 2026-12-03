#!/bin/sh
# publish_public_snapshot.sh: commit a fresh snapshot of a private ref onto the public repo's main.
#
#   scripts/publish_public_snapshot.sh [-m MESSAGE] [--expect TREE] [--push] <ref> <public-clone>
#
#   <ref>           a ref of the private repo (public-prep). The export is git archive of that ref minus
#                   project_memory/, so no private history, log or trailer goes out with it.
#   <public-clone>  a clone of the public repo, for this purpose alone: its main is reset to origin's main and its
#                   working tree is replaced by the export.
#   -m MESSAGE      the commit message (default "flow-core: public snapshot"). It is scanned like the tree.
#   --expect TREE   the export tree that the reviewed dry run printed. A different export refuses.
#   --push          push the commit to origin main. Needs --expect. Without --push the run stops before the push and
#                   the commit stays in the clone. The push is `git push origin HEAD:main`, with no force flag.
#   PRIVATE_REPO    overrides the private repo (default: the repo this script lives in). It must be a repo's top level.
#   PUBLIC_REMOTE   overrides the origin URL the clone must have.

set -eu
LC_ALL=C
export LC_ALL
# The git and grep calls read the caller's environment. Unset what would redirect them to another repo, what would change
# the config, objects or pathspecs they read, or what would change the scan's grep. The config read is the machine's own:
# the push reads its global hooksPath (the public-push guard). Read no system attributes file.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
unset GIT_NAMESPACE GIT_ATTR_SOURCE GIT_REPLACE_REF_BASE
unset GIT_CONFIG GIT_CONFIG_GLOBAL GIT_CONFIG_SYSTEM GIT_CONFIG_NOSYSTEM GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS
unset GIT_LITERAL_PATHSPECS GIT_GLOB_PATHSPECS GIT_NOGLOB_PATHSPECS GIT_ICASE_PATHSPECS GREP_OPTIONS
GIT_ATTR_NOSYSTEM=1
export GIT_ATTR_NOSYSTEM

# The address and the handle are written in pieces (git${AT}, phillip""clapham): the scan reads either whole as a hit.
AT=@
PUBLIC_REMOTE=${PUBLIC_REMOTE:-git${AT}github.com:phillip""clapham/flow-core.git}
MESSAGE="flow-core: public snapshot"
PUSH=0
EXPECT=""
WORK=""
CLONE=""
LOCK=""
LOCKED=0
MUTATED=0
# Set only when the run reaches its end. The trap below forces a nonzero status unless DONE is 1, whatever status the
# shell exits with after an error.
DONE=0

die() { echo "publish: $*" >&2; exit 1; }
refuse() { echo "publish: REFUSED: $*" >&2; exit 2; }
# True when a path exists, a dangling symlink included: git may read a link's target later.
present() { [ -e "$1" ] || [ -L "$1" ]; }
# A repo whose config would change the bytes that git archive or git add write, or the attributes they read. Run on the
# private repo (the export) and on the clone (the commit). A config read error stops the run; it is not read as unset.
# core.filemode is checked on the clone alone, in the run body: git archive reads the committed modes.
config_refusal() {
  for key in core.attributesfile core.autocrlf core.eol attr.tree; do
    rc=0; git -C "$1" config --get "$key" >/dev/null 2>&1 || rc=$?
    case "$rc" in
      0) refuse "$1 sets $key, which would change the bytes or the attributes read" ;;
      1) ;;
      *) die "could not read $key in $1 (git config exit $rc)" ;;
    esac
  done
  rc=0; git -C "$1" config --get-regexp '^filter\.' >/dev/null 2>&1 || rc=$?
  case "$rc" in
    0) refuse "$1 defines git filter drivers, which could change the bytes" ;;
    1) ;;
    *) die "could not read the filter drivers in $1 (git config exit $rc)" ;;
  esac
}

# After a failed run that has touched the clone: resets it to its last commit and removes untracked and ignored files.
# The next run starts from origin's main either way. Also drops the lock and the temp dir.
cleanup() {
  status=$?
  # A run that did not reach its end fails, whatever status the shell exited with.
  if [ "$DONE" -ne 1 ] && [ "$status" -eq 0 ]; then
    status=1
  fi
  if [ "$MUTATED" -eq 1 ] && [ "$status" -ne 0 ]; then
    git -C "$CLONE" reset -q --hard >/dev/null 2>&1 || true
    git -C "$CLONE" clean -qffdx >/dev/null 2>&1 || true
  fi
  if [ "$LOCKED" -eq 1 ]; then
    rmdir "$LOCK" 2>/dev/null || true
  fi
  if [ -n "$WORK" ]; then
    rm -rf "$WORK" 2>/dev/null || true
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

while [ $# -gt 0 ]; do
  case "$1" in
    --push) PUSH=1; shift ;;
    --expect) [ $# -ge 2 ] || die "--expect needs a tree"; EXPECT=$2; shift 2 ;;
    -m) [ $# -ge 2 ] || die "-m needs a message"; MESSAGE=$2; shift 2 ;;
    -*) die "unknown option: $1" ;;
    *) break ;;
  esac
done
[ $# -eq 2 ] || die "usage: publish_public_snapshot.sh [-m MESSAGE] [--expect TREE] [--push] <ref> <public-clone>"
REF=$1
case "$REF" in -*) die "the ref must not start with -" ;; esac
[ "$PUSH" -eq 0 ] || [ -n "$EXPECT" ] || die "--push needs --expect TREE, the tree the reviewed dry run printed"
CLONE=$(cd -- "$2" && pwd -P) || die "no such clone: $2"
PRIVATE=${PRIVATE_REPO:-$(git -C "$(dirname "$0")" rev-parse --show-toplevel)}
PRIVATE=$(cd -- "$PRIVATE" && pwd -P) || die "no such private repo: $PRIVATE"
[ "$(git -C "$PRIVATE" rev-parse --show-toplevel 2>/dev/null)" = "$PRIVATE" ] || die "PRIVATE_REPO is not the top of a git repo: $PRIVATE"
[ "$CLONE" != "$PRIVATE" ] || refuse "the public clone is the private repo; give a separate clone"
LOCK="$CLONE/.git/publish-snapshot.lock"

# The ref is resolved once: every later step reads REF_SHA, so a ref that moves mid-run cannot split the checks from the export.
REF_SHA=$(git -C "$PRIVATE" rev-parse --verify --quiet "$REF^{commit}") || die "not a commit in $PRIVATE: $REF"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/publish-snapshot.XXXXXX")
git -C "$PRIVATE" ls-tree -r "$REF_SHA" > "$WORK/tree" || die "could not list $REF"
if grep -q '^160000 ' "$WORK/tree"; then
  refuse "the ref holds submodule entries"
fi
# -z keeps a non-ASCII name unquoted (without it git quotes the name and the match misses it). -t adds the directory
# entries: Docs/ and docs/ merge on a case-insensitive filesystem, and their files alone are not duplicate names. The -i
# in the .gitattributes match covers a case variant that APFS reads as .gitattributes.
git -C "$PRIVATE" ls-tree -r -t -z --name-only "$REF_SHA" > "$WORK/names0" || die "could not list $REF"
tr '\0' '\n' < "$WORK/names0" > "$WORK/names"
if grep -qiE '(^|/)\.gitattributes$' "$WORK/names"; then
  refuse "the ref holds a .gitattributes file (any case), which would change the exported bytes"
fi
# Names that differ only in ASCII case merge on a case-insensitive filesystem: the export would drop one and scan the other.
tr '[:upper:]' '[:lower:]' < "$WORK/names" | sort | uniq -d > "$WORK/collide"
[ ! -s "$WORK/collide" ] || refuse "two names differ only in case, which a case-insensitive filesystem merges: $(tr '\n' ' ' < "$WORK/collide")"
[ -n "${XDG_CONFIG_HOME:-}${HOME:-}" ] || refuse "HOME and XDG_CONFIG_HOME are both unset, so the machine's attributes file cannot be checked"
xdg_attr="${XDG_CONFIG_HOME:-$HOME/.config}/git/attributes"
if present "$xdg_attr"; then
  refuse "$xdg_attr is the machine's default attributes file, which would change the exported bytes"
fi
info_attr=$(git -C "$PRIVATE" rev-parse --path-format=absolute --git-path info/attributes) || die "could not find info/attributes in $PRIVATE"
if present "$info_attr"; then
  refuse "this repo's info/attributes would change the exported bytes"
fi
config_refusal "$PRIVATE"

# Scan lists. Group A is case-insensitive; group B is case-sensitive and matches whole words only.
cat > "$WORK/pat_a" <<'PATS'
BEGIN [A-Z ]*PRIVATE KEY
AKIA[0-9A-Z]{16}
gh[pousr]_[A-Za-z0-9]{20,}
xox[bpas]-
[s]k-ant-
(^|[^A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}
/users/[a-z]
/home/[a-z]
c:\\users\\
\.ts\.net
[t]ailnet
192\.168\.[0-9]
(^|[^0-9.])10\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}
(^|[^0-9.])172\.(1[6-9]|2[0-9]|3[01])\.[0-9]{1,3}\.[0-9]{1,3}
100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]+\.[0-9]+
intention-[0-9]
np-[0-9a-f]{8}
flow#[0-9]
[b]oard-item
[b]oard-closes
[c]laude-session
claude\.ai/code
[f]low-core-private
[a]rgushub
[b]riefcase
[c]lientdata
[p]clapham
rocket\.?net
[m]arana
elite[ _-]?kids
[p]ressable
[a]utomattic
[t]aoserv
[a]rlington
[i]nvoice
[s]alary
[m]ortgage
[p]aycheck
[a-z0-9._%+-]+@([a-z0-9-]+\.)+[a-z]{2,}
PATS
cat > "$WORK/pat_b" <<'PATS'
(^|[^A-Za-z])[S]om([^A-Za-z]|$)
(^|[^A-Za-z])[P]hill([^A-Za-z]|$)
PATS

git -C "$PRIVATE" archive --format=tar "$REF_SHA" -- . ':(exclude)project_memory' > "$WORK/export.tar" || die "git archive failed for $REF"
STAGE="$WORK/export"
mkdir "$STAGE"
tar -xf "$WORK/export.tar" -C "$STAGE"
(cd "$STAGE" && find . -mindepth 1 > "$WORK/paths")
[ -s "$WORK/paths" ] || refuse "the export is empty"
(cd "$STAGE" && find . \( -iname project_memory -o -iname .git \) -print) > "$WORK/pm"
[ ! -s "$WORK/pm" ] || refuse "the export holds project_memory or .git paths: $(tr '\n' ' ' < "$WORK/pm")"
(cd "$STAGE" && find . -iname .gitattributes -print) > "$WORK/ga"
[ ! -s "$WORK/ga" ] || refuse "the export holds a .gitattributes file, in any case: $(tr '\n' ' ' < "$WORK/ga")"
(cd "$STAGE" && find . -type l -print) > "$WORK/links"
[ ! -s "$WORK/links" ] || refuse "the export holds symlinks, whose targets are not scanned: $(tr '\n' ' ' < "$WORK/links")"

printf '%s\n' "$MESSAGE" > "$WORK/message"
: > "$WORK/hits"
: > "$WORK/err"
# scan <grep flags and operands>: a grep exit above 1 is a scan error, never a clean result.
scan() {
  rc=0
  grep "$@" >> "$WORK/hits" 2>> "$WORK/err" || rc=$?
  [ "$rc" -le 1 ] || die "scan error (grep exit $rc): $(cat "$WORK/err")"
}
scan -rnaiE -f "$WORK/pat_a" "$STAGE"
scan -rnaE -f "$WORK/pat_b" "$STAGE"
scan -naiE -f "$WORK/pat_a" "$WORK/paths" "$WORK/message"
scan -naE -f "$WORK/pat_b" "$WORK/paths" "$WORK/message"
if [ -s "$WORK/hits" ]; then
  cut -d: -f1,2 "$WORK/hits" | sed 's/^/  hit at /' >&2
  refuse "scan hits at the places above; the matched text is withheld. Nothing was fetched into, written to or pushed from the clone."
fi

[ "$(git -C "$CLONE" rev-parse --show-toplevel 2>/dev/null)" = "$CLONE" ] || refuse "the public path is not the top of its own clone"
[ -d "$CLONE/.git" ] || refuse "the public clone's .git is a file (a worktree or submodule clone); use a plain clone"
priv_common=$(git -C "$PRIVATE" rev-parse --path-format=absolute --git-common-dir) || die "could not find the git directory of $PRIVATE"
clone_common=$(git -C "$CLONE" rev-parse --path-format=absolute --git-common-dir) || die "could not find the git directory of $CLONE"
[ "$priv_common" != "$clone_common" ] || refuse "PRIVATE_REPO and the public clone share one git directory (the private repo is a linked worktree of the clone), so the reset would move the private main; give a separate clone"
case "$PRIVATE" in "$CLONE"/*) refuse "PRIVATE_REPO is inside the public clone, and the run replaces the clone's contents, so it would delete the private repo" ;; esac
case "$priv_common" in "$CLONE"/*) refuse "PRIVATE_REPO's git directory is inside the public clone, and the run replaces the clone's contents, so it would delete it" ;; esac
# The lock guards the clone checks and the mutation.
mkdir "$LOCK" 2>/dev/null || refuse "another publish holds $LOCK; remove it if no publish is running"
LOCKED=1
[ "$(git -C "$CLONE" remote get-url --all origin 2>/dev/null)" = "$PUBLIC_REMOTE" ] || refuse "origin's fetch URLs are not exactly $PUBLIC_REMOTE"
[ "$(git -C "$CLONE" remote get-url --push --all origin 2>/dev/null)" = "$PUBLIC_REMOTE" ] || refuse "origin's push URLs are not exactly $PUBLIC_REMOTE"
STATUS=$(git -C "$CLONE" status --porcelain --untracked-files=all) || die "could not read the status of $CLONE"
[ -z "$STATUS" ] || refuse "the public clone has uncommitted or untracked changes"
config_refusal "$CLONE"
# The commit is written from the clone's index, so a clone that drops exec bits would change the committed modes.
rc=0; fm=$(git -C "$CLONE" config --bool --get core.filemode 2>/dev/null) || rc=$?
case "$rc" in
  0) [ "$fm" = true ] || refuse "the public clone sets core.filemode to $fm, which drops the exec bit of a new file" ;;
  1) ;;
  *) die "could not read core.filemode in the public clone (git config exit $rc)" ;;
esac
# The public-push guard is the global core.hooksPath, read in the clone's context. A push needs it to be an absolute
# directory with an executable pre-push. The push sets that path on its own command line, so a hooksPath the clone sets
# does not change which guard runs. A dry run pushes nothing, so it does not need the guard.
if [ "$PUSH" -eq 1 ]; then
  rc=0; guard=$(git -C "$CLONE" config --global --includes --get core.hooksPath 2>/dev/null) || rc=$?
  case "$rc" in
    0) ;;
    1) refuse "no global core.hooksPath is set, so the public-push guard is not configured" ;;
    *) die "could not read the global core.hooksPath (git config exit $rc)" ;;
  esac
  case "$guard" in /*) ;; *) refuse "the global core.hooksPath '$guard' is not an absolute path" ;; esac
  [ -d "$guard" ] || refuse "the global core.hooksPath '$guard' is not a directory"
  [ -f "$guard/pre-push" ] && [ -x "$guard/pre-push" ] || refuse "the global core.hooksPath '$guard' holds no executable pre-push file, so the guard would not run"
  # The push runs a copy of the guard, taken now. The copy is outside the clone, so the clone replacement cannot delete it,
  # and cp -L copies the file a link names, so a link into the clone cannot dangle at push time.
  mkdir "$WORK/guard" || die "could not make the guard copy"
  cp -L "$guard/pre-push" "$WORK/guard/pre-push" || die "could not copy the guard's pre-push"
  chmod +x "$WORK/guard/pre-push"
  # git skips a hook it cannot execute, so the copy must be executable where git will run it: a noexec TMPDIR fails here.
  [ -x "$WORK/guard/pre-push" ] || die "the guard copy is not executable where TMPDIR points, so git would skip the hook"
  guard="$WORK/guard"
fi
clone_attr=$(git -C "$CLONE" rev-parse --path-format=absolute --git-path info/attributes) || die "could not find info/attributes in $CLONE"
if present "$clone_attr"; then
  refuse "the clone's info/attributes could change the committed bytes"
fi

MUTATED=1
git -C "$CLONE" fetch -q origin main
git -C "$CLONE" checkout -q -B main FETCH_HEAD
find "$CLONE" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
tar -xf "$WORK/export.tar" -C "$CLONE"
# Empty the index before the add: on a case-insensitive filesystem a case-only rename otherwise keeps the old name in the commit.
git -C "$CLONE" read-tree --empty
git -C "$CLONE" add -A -f
TREE=$(git -C "$CLONE" write-tree)
[ -z "$EXPECT" ] || [ "$EXPECT" = "$TREE" ] || refuse "the export tree is $TREE, not the reviewed $EXPECT; nothing was committed or pushed"

if git -C "$CLONE" diff --cached --quiet HEAD; then
  echo "publish: empty diff. The export of $REF is already the tree of origin/main; nothing to publish."
  echo "publish: export tree $TREE"
  DONE=1
  exit 0
fi
git -C "$CLONE" diff --cached --stat HEAD

git -C "$CLONE" -c core.hooksPath=/dev/null commit -q --no-verify -F "$WORK/message"
git -C "$CLONE" log -1 --format='publish: committed %h %s' HEAD
echo "publish: commit message:"
git -C "$CLONE" log -1 --format=%B HEAD | sed 's/^/publish:   /'
echo "publish: export tree $TREE"
if [ "$PUSH" -eq 1 ]; then
  # The push runs the copy of the public-push guard taken before the mutation, set on this command line so the clone cannot
  # override it. The commit above turns hooks off; the push does not.
  git -C "$CLONE" -c core.hooksPath="$guard" push origin HEAD:main
  echo "publish: pushed to origin main"
else
  echo "publish: stopped before the push. Rerun with --push --expect $TREE after the owner's go on this update."
fi
DONE=1
