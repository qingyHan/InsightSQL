#!/usr/bin/env bash
set -euo pipefail
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate dlcv
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e "apps/api[train-core]"
python -m pip install bitsandbytes>=0.46.0
python modeling/training/preflight_nl_ir_training.py --bundle-manifest modeling/configs/generated/combined/bundle_manifest.json --recommended-output-dir modeling/training/runs/nl_ir_pipeline_combined_real --output modeling/reports/nl-ir-training-preflight-combined.json
