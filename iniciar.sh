#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
uv sync
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python lab.py doctor
.venv/bin/python lab.py bench
