#!/bin/bash
# Sample the load average every 15 s into $1 until killed.
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
: "${SCRATCH:?set SCRATCH to a folder for logs and the key file}"
while true; do echo "$(date -u +%H:%M:%S) $(cut -d' ' -f1-3 /proc/loadavg)" >> "$1"; sleep 15; done
