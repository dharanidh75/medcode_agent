#!/usr/bin/env bash
# Local checks only. No migrations, real patient inputs or deployment.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
backend="${BACKEND_PYTHON:-$root/src/backend/.venv/bin/python}"
model="${MODEL_PYTHON:-$root/src/local_model/.venv/bin/python}"
for tool in node npm tesseract pdfinfo pdftoppm; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
for executable in "$backend" "$model"; do
  test -x "$executable" || { echo 'Prepare both Python environments first.' >&2; exit 1; }
done
tesseract --list-langs | grep -Fx eng >/dev/null
(
  cd "$root/src/backend"
  "$backend" -m unittest discover -s tests
)
(
  cd "$root/src/local_model"
  "$model" -m unittest discover
  "$model" benchmark.py --batch-size 18 --repeats 100
)
(
  cd "$root/src/frontend"
  node --test tests/*.mjs
  npm run lint
  npm run build
)
echo 'Local checks passed. Live checks remain in RELEASE.md.'
