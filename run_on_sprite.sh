#!/usr/bin/env bash
# One day's work, run by the Sprite's daily automation.
#
# The HTTP server is a separate Sprite service and is not started here, so
# this script can be run by hand at any time without fighting it for a port.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p /data
export LIFER_DB="${LIFER_DB:-/data/lifer.sqlite}"
export LIFER_CONTROL_DB="${LIFER_CONTROL_DB:-/data/control.sqlite}"
export PYTHONPATH="$PWD"
exec python3 -m lifer.daily --genomes "${LIFER_GENOMES_PER_DAY:-12}"
