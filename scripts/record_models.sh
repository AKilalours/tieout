#!/usr/bin/env bash
# Record real model outputs on this Mac, so CI can replay exactly what each model said.
# Needs Ollama (ollama.com). Pulls every model in evals/models.json the first time.
# Safe to run again: answers already recorded are reused, only new prompts call a model.
set -euo pipefail
cd "$(dirname "$0")/.."
# Keep the Mac awake for the whole run; a sleeping Mac froze the first run.
if [ -z "${TIEOUT_AWAKE:-}" ] && command -v caffeinate >/dev/null; then
  TIEOUT_AWAKE=1 exec caffeinate -dimsu "$0" "$@"
fi
command -v ollama >/dev/null || { echo "Install Ollama from https://ollama.com first"; exit 1; }
curl -sf http://localhost:11434/api/tags >/dev/null || { echo "Start Ollama first (open the Ollama app)"; exit 1; }
# An environment of its own, so nothing here changes the packages your other projects use.
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -e ".[dev]"
# Every local model the comparison or the judges use. A model that will not pull (a renamed tag,
# not enough memory) is skipped and reported as "not available" in the results, never faked.
for m in $(.venv/bin/python -c "import json;s=json.load(open('evals/models.json'));print(' '.join(x['model'] for x in s['candidates']+s.get('judges',[]) if 'model' in x))"); do
  if ollama list | awk '{print $1}' | grep -qx "$m"; then continue; fi
  echo "Pulling $m ..."; ollama pull "$m" || echo "Could not pull $m: it will be reported as not available."
done
# Deal results must come from the current code. Rebuild them when a spreadsheet engine is here.
if command -v soffice >/dev/null || [ -x /Applications/LibreOffice.app/Contents/MacOS/soffice ]; then
  PATH="/Applications/LibreOffice.app/Contents/MacOS:$PATH" .venv/bin/python -m evals.run >/dev/null
else
  echo "No LibreOffice here: using the deal results already in out/ (rebuilt Dec 16 with the current code)."
fi
export TIEOUT_LLM_MODE=record
# One fixed judge for the comparison table. The calibration step below scores every judge.
export JUDGE_BASE_URL="${JUDGE_BASE_URL:-http://localhost:11434/v1}"
export JUDGE_MODEL="${JUDGE_MODEL:-qwen2.5:7b}"
.venv/bin/python -m evals.compare --deals 8 --mode record
.venv/bin/python -m evals.calibrate --mode record
echo
echo "Recorded $(find evals/recordings -name '*.json' | wc -l | tr -d ' ') model answers in evals/recordings/"
echo "Texts to label: evals/results/judged_texts.json  ->  .venv/bin/streamlit run evals/label_app.py"
