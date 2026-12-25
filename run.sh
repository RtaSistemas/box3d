#!/usr/bin/env bash
# run.sh — start box3d from the source code, without an installation.
#
# Usage:
#   ./run.sh render --profile mvs
#
# On the first start, the script makes the data/ folder and puts one sample
# cover and one sample game logo in it.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INPUTS="${SCRIPT_DIR}/data/inputs"

if [ ! -d "${SCRIPT_DIR}/data" ]; then
    mkdir -p "${INPUTS}/covers" "${INPUTS}/marquees"
    cp "${SCRIPT_DIR}/gui/sample_cover.webp" "${INPUTS}/covers/sample.webp"
    cp "${SCRIPT_DIR}/gui/sample_logo.webp"  "${INPUTS}/marquees/sample.webp"
    echo "Sample cover: data/inputs/covers/sample.webp"
fi

PYTHONPATH="${SCRIPT_DIR}" exec python3 "${SCRIPT_DIR}/cli/main.py" "$@"
