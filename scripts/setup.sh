#!/usr/bin/env bash
# Install into this checkout; leave existing model credentials untouched.
set -euo pipefail
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"
WARM_MODELS=0
case "${1:-}" in
  "") ;;
  --warm-models) WARM_MODELS=1 ;;
  *) printf 'Usage: %s [--warm-models]\n' "$0" >&2; exit 2 ;;
esac
if [[ $# -gt 1 ]]; then
  printf 'Usage: %s [--warm-models]\n' "$0" >&2
  exit 2
fi
SETUP_STARTED=$SECONDS
REDLINE_PYTHON="${REDLINE_PYTHON:-python3}"
command -v "$REDLINE_PYTHON" >/dev/null || { printf 'Install Python 3.11+ first.\n' >&2; exit 1; }
"$REDLINE_PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Python 3.11+ is required")'
command -v node >/dev/null || { printf 'Install Node.js 24 LTS and npm first.\n' >&2; exit 1; }
command -v npm >/dev/null || { printf 'npm is required.\n' >&2; exit 1; }
node -e 'const [major, minor] = process.versions.node.split(".").map(Number); if (!(major === 20 && minor >= 19 || major === 22 && minor >= 12 || major >= 24)) { console.error("Use Node.js 24 LTS (Vite requires 20.19+ or 22.12+)"); process.exit(1); }'
if [[ ! -x .venv/bin/python ]]; then
  "$REDLINE_PYTHON" -m venv .venv
fi
.venv/bin/python -m pip install --no-cache-dir -r requirements.txt
npm ci --prefix frontend --cache "$PROJECT_ROOT/var/npm-cache" --no-fund --no-audit
.venv/bin/python - <<'PY'
from pathlib import Path
from backend.app.model_client import warm_gemma_tokenizer

print('Preparing the local Gemma tokenizer...', flush=True)
warm_gemma_tokenizer(Path.cwd())
PY
if [[ ! -e .env ]]; then
  cp .env.example .env
  printf '\nCreated .env from the example. Add a provider key to enable AI review.\n'
else
  printf '\nPreserved existing .env.\n'
fi
printf 'Dependency/setup time: %ss\n' "$((SECONDS - SETUP_STARTED))"
if [[ "$WARM_MODELS" -eq 1 ]]; then
  .venv/bin/python - <<'PY'
import json
import time
from pathlib import Path
from backend.app.embeddings import warm_embeddings
from backend.app.extractors.docling_reader import extract_pages

started = time.monotonic()
root = Path.cwd()
samples = {}
for matter in json.loads((root / "matters.json").read_text()):
    for document in matter.get("documents", []):
        if document["type"] in {"pdf", "pdf_scanned", "image"}:
            samples.setdefault(document["type"], document)
for kind, source in samples.items():
    print(f"Preparing Docling {kind} pipeline...", flush=True)
    result = extract_pages(root / source["filename"], root / "var" / "extraction-cache",
                           force_ocr=kind in {"pdf_scanned", "image"})
    if result["status"] != "success" or any(not page["text"].strip() for page in result["pages"]):
        raise SystemExit(f"Docling warm-up was incomplete for {kind}; inspect the source and retry.")
print(f"Docling warm-up time: {time.monotonic() - started:.1f}s")
print('Preparing local evidence embeddings...', flush=True)
warm_embeddings(root / 'var')
PY
else
  printf 'Use --warm-models to prepare Docling/OCR and local evidence embeddings.\n'
fi
printf 'Total setup time: %ss\nStart with ./scripts/start.sh\n' "$((SECONDS - SETUP_STARTED))"
