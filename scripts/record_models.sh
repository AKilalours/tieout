#!/usr/bin/env bash
# Record real model outputs on this Mac, so CI can replay exactly what each model said.
# Needs Ollama (ollama.com). Pulls two local models the first time (about 5 GB each).
set -euo pipefail
cd "$(dirname "$0")/.."
command -v ollama >/dev/null || { echo "Install Ollama from https://ollama.com first"; exit 1; }
curl -sf http://localhost:11434/api/tags >/dev/null || { echo "Start Ollama first (open the Ollama app)"; exit 1; }
for m in qwen2.5:7b llama3.1:8b; do
  ollama list | grep -q "^${m}" || ollama pull "$m"
done
python3 -m pip install -q -e .
export TIEOUT_LLM_MODE=record
# The judge must be the same for every candidate. Point JUDGE_* at a stronger hosted model if you
# have one; otherwise a local model judges, and the results file says so.
export JUDGE_BASE_URL="${JUDGE_BASE_URL:-http://localhost:11434/v1}"
export JUDGE_MODEL="${JUDGE_MODEL:-qwen2.5:7b}"
python3 -m evals.compare --deals 8 --mode record
echo
echo "Recorded $(find evals/recordings -name '*.json' | wc -l | tr -d ' ') model answers in evals/recordings/"
