#!/usr/bin/env bash
# test_cli_variations.sh — start the CLI as a user does and examine the exit codes.
#
# All files go to a temporary folder. The script stops at the first failure.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir "$TMP/covers"
cp "${SCRIPT_DIR}/tests/assets/cover.webp" "$TMP/covers/game.webp"
mkdir "$TMP/screens"
cp "${SCRIPT_DIR}/tests/assets/screenshot.png" "$TMP/screens/game.png"
printf 'system,game,button_bottom\nSNES,,Jump\n' > "$TMP/setups.csv"
printf 'buttons,action\nselect+r1,Save state\n' > "$TMP/hotkeys.csv"

box3d()  { PYTHONPATH="${SCRIPT_DIR}" python3 "${SCRIPT_DIR}/cli/main.py" "$@"; }
mix()    { box3d mix --input "$TMP/covers" --output "$TMP/mixes" --screenshots-dir "$TMP/screens" "$@"; }
gamepad() { box3d gamepad --input "$TMP/covers" --output "$TMP/gamepads" --setups "$TMP/setups.csv" "$@"; }
render() { box3d render --input "$TMP/covers" --output "$TMP/boxes" "$@"; }

accept() { echo "  OK expected:     $*"; "$@" > "$TMP/log" 2>&1 || { cat "$TMP/log"; echo "FAILED: $*"; exit 1; }; }
refuse() { echo "  error expected:  $*"; ! "$@" > "$TMP/log" 2>&1 || { echo "FAILED, no error: $*"; exit 1; }; }

echo "[1/3] Values that box3d must refuse"
refuse render --profile mvs --darken 300
refuse render --profile mvs --size 33 --dry-run
refuse render --profile mvs --blur-radius -10
refuse render --profile mvs --template-opacity 2
refuse render --profile snes --rgb 1.0,AB
refuse render --profile mvs --rgb 1,1,1.2
refuse render --profile mvs --workers 0
refuse render --profile mvs --art cover
refuse render --profile snes-cart --missing-logo empty
refuse render --profile mvs --top-logo missing.png
refuse render --profile no-such-profile
refuse box3d render --profile mvs --input missing-folder
refuse mix
refuse mix --box snes-cart
refuse mix --cartridge snes-cart --disc cd-disc
refuse gamepad --controller wii
refuse gamepad --controller ps4 --box snes --cartridge snes-cart
refuse gamepad --controller ps4 --setups missing.csv

echo "[2/3] Commands without a render"
accept box3d profiles list
accept box3d profiles validate
accept box3d check --profile snes-cart --input "$TMP/covers"
accept box3d prepare --folder covers --inputs "$TMP" --crop 1,2,1,2

echo "[3/3] Groups of render options"
accept render --profile mvs --blur-radius 0 --darken 0
accept render --profile snes --rgb 1.2,1.2,1.2 --dry-run
accept render --profile arcade --plastic-color 2f6fd0 --dry-run
accept render --profile dvd --spine-source right --cover-fit crop --dry-run
accept render --profile mvs --no-rotate --no-logos --output-format png --size 50 --dry-run
accept render --profile arcade --workers auto --skip-existing --dry-run
accept render --profile mvs --shadow --reflection --warp-kernel catrom --dry-run
accept render --profile gba --spine-title --no-game-logo --no-fixed-logos --dry-run
accept render --profile snes --no-spine --template-opacity 0.5 --dry-run
accept render --profile snes-cart --art cover --missing-logo fallback --dry-run
accept render --profile dvd --art logo --missing-logo title --test game
accept mix --box snes --cartridge snes-cart --cartridge-color c02020
accept mix --disc cd-disc --no-screenshot --no-marquee --dry-run
accept gamepad --controller xbox360 --system SNES --cartridge snes-cart
accept gamepad --controller 8bitdo-pro3 --no-marquee --no-hotkeys --size 50 --dry-run

test -s "$TMP/boxes/game.webp" && test -s "$TMP/boxes/box3d-test.webp" && test -s "$TMP/mixes/game.webp" && test -s "$TMP/gamepads/game.webp"
echo "All CLI tests passed."
