#!/bin/sh
exec uv run --project "$(dirname "$0")/.." hog-noise-compile-shaders "$@"
