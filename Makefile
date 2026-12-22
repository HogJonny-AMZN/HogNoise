# Makefile: the task dispatcher.
#
# Rationale, and the rule this file exists to obey: Docs/standards/tooling.md
#
#   HARD RULE: every recipe is a single `uv` invocation.
#
# No conditionals, no loops, no OS branching, no multi-command sequences. All of that lives in Python under tools/, where
# it is cross-platform by construction and can be tested; tests/test_tooling.py enforces this. Keep this file a
# dispatcher and losing make costs typing, nothing more:
#
#   make check    ==    uv run python tools/check.py
#
# Compatible with GNU Make 3.81 (the build commonly found on Windows and macOS): no .ONESHELL, no $(file ...), no
# .RECIPEPREFIX.

.DEFAULT_GOAL := help

.PHONY: help sync check fast test lint format docs adapters journal board streams hooks hooks-check doctor shaders spec csharp-tables

help:
	@echo Every task is a thin wrapper over uv. Without make, each is one uv command, and Docs/standards/tooling.md lists them
	@echo   make sync        - install the dependencies, dev group included
	@echo   make check       - the full gate, every check CI runs in the same order. Run this before pushing
	@echo   make fast        - the fast stages only, which is what the pre-commit hook runs
	@echo   make test        - the tests only, as the gate runs them, with a temp folder of their own
	@echo   make lint        - ruff check
	@echo   make format      - ruff format, writes changes
	@echo   make docs        - the documentation checks only
	@echo   make adapters    - generate the adapters and skills mirrors of the enabled harnesses
	@echo   make journal     - render the journal index page, which is git-ignored and never committed
	@echo   make board       - render the board page from its row files, which is git-ignored and never committed
	@echo   make streams     - print the work streams and write their page, which is git-ignored and never committed
	@echo   make hooks       - install the git hooks in this clone, once
	@echo   make hooks-check - say whether the git hooks are installed
	@echo   make doctor      - say whether this machine is ready to work here, and what to do if not
	@echo   make shaders     - write the HLSL, GLSL, SPIR-V, Metal, tables and manifest from noise.wgsl with the pinned naga
	@echo   make spec        - write the port spec under spec/ from hog_noise, and --check checks it
	@echo   make csharp-tables - write Tables.g.cs of the port in packages/csharp from spec/tables, after make spec

sync:
	uv sync --group dev

check:
	uv run python tools/check.py

fast:
	uv run python tools/check.py --fast

test:
	uv run python tools/check.py --only tests

lint:
	uv run ruff check .

format:
	uv run ruff format .

docs:
	uv run python tools/check_docs.py

adapters:
	uv run python tools/sync_adapters.py --write

journal:
	uv run python tools/render_journal_index.py

board:
	uv run python tools/render_board.py

streams:
	uv run python tools/render_streams.py --page

hooks:
	uv run python tools/install_hooks.py

hooks-check:
	uv run python tools/install_hooks.py --check

doctor:
	uv run python tools/doctor.py

shaders:
	uv run hog-noise-emit-shaders

spec:
	uv run hog-noise-spec

csharp-tables:
	uv run hog-noise-csharp-tables
