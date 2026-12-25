#!/usr/bin/env bash
# test.sh — make the visual report from the source code, without an installation.
#
# Usage:
#   ./test.sh
#   ./test.sh --open --workers 8
#   ./test.sh --covers ~/my-covers

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHONPATH="${SCRIPT_DIR}" exec python3 "${SCRIPT_DIR}/tests/run_visual_tests.py" "$@"
