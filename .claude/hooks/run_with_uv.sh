#!/usr/bin/env bash
# run_with_uv: run a Claude Code hook under the Python uv finds, finding uv where its installer puts it.
#
# The harness starts a hook with its own path. A uv installed after the harness started is not on that path, and a
# hook whose command is not found is a non-blocking error: the call goes ahead unchecked. So this takes the first uv
# that is a file it can run: on the path, then in UV_INSTALL_DIR, then in .local/bin under HOME and under USERPROFILE
# (where the installer puts it by default, on Windows under USERPROFILE).
#
# uv only finds the Python (`uv python find`, which never downloads one), and the hook runs under that Python, so the
# hook's exit code is the only one the harness sees (2 refuses the call). uv's own failure would exit 2 as well, and
# with no Python yet it would refuse every shell call, the `uv sync` that brings one included. With no hook file it
# can read, no uv, or no Python, this says so on one line and exits 1, which the harness shows and does not block
# on. Bash builtins only, besides uv, so it runs on a path with nothing else on it.
#
# Wired in .claude/settings.json:   bash ".../run_with_uv.sh" ".../no_inline_python.py"
hook=${1##*/}
hook=${hook##*\\}
hook=${hook:-the hook}
# Python's exit for a file it cannot open is 2, a refusal; started with no file, it would run stdin as a program.
# The open, not -r: on Windows -r says yes to a file this account is denied reading.
if ! [ -f "$1" ] || ! { : <"$1"; } 2>/dev/null; then  # no hook named is no file either
  echo "$hook did not run: ${1:-no hook named}${1:+ is not a file it can read}, so this call goes unchecked;" \
    "the hook's command is the one Docs/standards/compatibility-matrix.md shows" >&2
  exit 1
fi
uv=
for candidate in "$(command -v uv)" "${UV_INSTALL_DIR:+$UV_INSTALL_DIR/uv}" "${HOME:+$HOME/.local/bin/uv}" \
  "${USERPROFILE:+$USERPROFILE/.local/bin/uv}"; do
  if [ -f "$candidate" ] && [ -x "$candidate" ]; then  # an empty candidate is no file either
    uv=$candidate
    break
  fi
done
if [ -z "$uv" ]; then
  echo "$hook did not run: no uv it can run on the path, in UV_INSTALL_DIR or in .local/bin under HOME or" \
    "USERPROFILE, so this call goes unchecked; follow Set up this machine (Docs/standards/tooling.md)" >&2
  exit 1
fi
# --no-config: a uv floor in pyproject.toml (required-version) cannot refuse the find.
# </dev/null keeps the hook's input for the hook.
find=("$uv" python find --no-config --no-project)
python=$("${find[@]}" </dev/null 2>/dev/null) || python=
python=${python%%$'\n'*}  # uv names one Python, on one line
python=${python%$'\r'}
if ! { [ -f "$python" ] && [ -x "$python" ]; }; then  # an empty answer is no file either
  # uv is asked again only here, for its own reason (its first line), so a cause other than no Python shows as itself.
  if [ -n "$python" ]; then
    reason="uv named $python, which it cannot run"
  else
    reason=$("${find[@]}" </dev/null 2>&1 >/dev/null)
    reason=${reason%%$'\n'*}
    reason=${reason%$'\r'}
    reason="uv: ${reason:-no reason given}"
  fi
  echo "$hook did not run: uv gave no Python to run it with ($reason), so this call goes unchecked; uv sync" \
    "installs one (Set up this machine, Docs/standards/tooling.md)" >&2
  exit 1
fi
exec "$python" "$@"
