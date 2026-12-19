PYTHON ?= python3
API_PYTHONPATH := apps/api:.
UV_PYTHON := PYTHONDONTWRITEBYTECODE=1 uv run python
CONTAINER_RUNTIME ?= $(shell if command -v podman >/dev/null 2>&1; then echo podman; else echo docker; fi)
FULL_VERIFY_ARGS ?=
REFRESH_TRAINING_OPS_ARGS ?=
LOCAL_LLM_MODEL_ID ?= Qwen/Qwen2.5-Coder-7B-Instruct
LOCAL_LLM_SERVED_MODEL_NAME ?= xiyan_sql_qwencoder_7b
DLCV_PYTHON ?= uv run --project apps/api python
DLCV_IMPORT_MODULES := --import-module modeling.training.run_nl_ir_pipeline --import-module torch --import-module datasets --import-module transformers --import-module peft --import-module accelerate
DLCV_SMOKE_BASE_MODEL ?= onnx-internal-testing/tiny-random-Qwen2ForCausalLM
DLCV_SMOKE_SERVED_MODEL_ID ?= nl-ir-tiny-smoke-lora
DLCV_SMOKE_BACKEND ?= adapter_artifact
DLCV_SMOKE_MAX_STEPS ?= 1
DLCV_SMOKE_MAX_SEQ_LENGTH ?= 128
DLCV_SMOKE_MICRO_BATCH_SIZE ?= 1
DLCV_SMOKE_GRADIENT_ACCUMULATION_STEPS ?= 1
DLCV_SMOKE_EVAL_LIMIT ?= 3

.PHONY: structure-check test-governance-check api-lint api-type api-openapi-check batch0-verify full-verify refresh-training-ops-assets start-local-llm-vllm verify-local-llm check-dlcv-training-runtime train-combined-nl-ir-pipeline-smoke-dlcv build-combined-training-execution-report diagbench diagbench-baseline api-dev api-test api-compile web-dev web-lint web-types web-build web-test container-up container-down podman-up podman-down docker-up docker-down

diagbench:
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(API_PYTHONPATH) uv run --project apps/api python -m evaluation.diagbench.run_diagbench

diagbench-baseline:
	INSIGHTSQL_LLM_TIMEOUT_SECONDS=120 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(API_PYTHONPATH) uv run --project apps/api python -m evaluation.diagbench.run_baseline

structure-check:
	$(UV_PYTHON) tools/ci/check_repository_structure.py

test-governance-check:
	$(UV_PYTHON) tools/ci/check_test_governance.py

api-lint:
	cd apps/api && PYTHONDONTWRITEBYTECODE=1 uv run ruff check --no-cache app tests ../../tools/ci

api-type:
	cd apps/api && PYTHONDONTWRITEBYTECODE=1 uv run mypy --no-incremental app

api-openapi-check:
	cd apps/api && PYTHONDONTWRITEBYTECODE=1 uv run python -m scripts.export_openapi --check

web-lint:
	cd apps/web && npm run lint

web-types:
	cd apps/web && npm run check:types

batch0-verify: structure-check test-governance-check api-lint api-type api-openapi-check api-compile api-test web-lint web-types web-test web-build

full-verify:
	PYTHONDONTWRITEBYTECODE=1 uv run --project apps/api python tools/dev/full_verify.py $(FULL_VERIFY_ARGS)

refresh-training-ops-assets:
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(API_PYTHONPATH) uv run --project apps/api python -m evaluation.workflows.refresh_training_ops_assets --output modeling/reports/training-ops-refresh-latest.json $(REFRESH_TRAINING_OPS_ARGS)

start-local-llm-vllm:
	SERVED_MODEL_NAME=$(LOCAL_LLM_SERVED_MODEL_NAME) bash tools/dev/run_local_llm_vllm.sh $(LOCAL_LLM_MODEL_ID)

verify-local-llm:
	bash tools/dev/verify_local_llm.sh

check-dlcv-training-runtime:
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(API_PYTHONPATH) uv run --project apps/api python tools/dev/check_training_runtime.py --python-command "$(DLCV_PYTHON)" $(DLCV_IMPORT_MODULES)

train-combined-nl-ir-pipeline-smoke-dlcv:
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(API_PYTHONPATH) $(DLCV_PYTHON) -m modeling.training.run_nl_ir_pipeline --bundle-manifest modeling/configs/generated/combined/bundle_manifest.json --pipeline-output-dir modeling/training/runs/nl_ir_pipeline_combined_smoke_dlcv --variant chat --base-model $(DLCV_SMOKE_BASE_MODEL) --served-model-id $(DLCV_SMOKE_SERVED_MODEL_ID) --backend $(DLCV_SMOKE_BACKEND) --max-steps $(DLCV_SMOKE_MAX_STEPS) --max-seq-length $(DLCV_SMOKE_MAX_SEQ_LENGTH) --micro-batch-size $(DLCV_SMOKE_MICRO_BATCH_SIZE) --gradient-accumulation-steps $(DLCV_SMOKE_GRADIENT_ACCUMULATION_STEPS) --eval-limit $(DLCV_SMOKE_EVAL_LIMIT)

build-combined-training-execution-report:
	PYTHONDONTWRITEBYTECODE=1 uv run --project apps/api python -m modeling.training.build_training_execution_report --pipeline-manifest modeling/training/runs/nl_ir_pipeline_combined_smoke_dlcv/pipeline_manifest.json --output modeling/reports/combined-training-execution-report-latest.json --run-label combined_smoke_dlcv

api-dev:
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$(API_PYTHONPATH) $(PYTHON) -m uvicorn app.main:app --app-dir apps/api --reload --port 8000

api-test:
	cd apps/api && PYTHONDONTWRITEBYTECODE=1 uv run pytest -q

api-compile:
	$(UV_PYTHON) tools/ci/check_python_syntax.py apps/api/app apps/api/scripts apps/api/tests evaluation modeling tools

web-dev:
	cd apps/web && npm run dev

web-build:
	cd apps/web && npm run build

web-test:
	cd apps/web && npm run test

container-up:
	$(CONTAINER_RUNTIME) compose -f infra/docker/docker-compose.yml up --build

container-down:
	$(CONTAINER_RUNTIME) compose -f infra/docker/docker-compose.yml down

podman-up: CONTAINER_RUNTIME=podman
podman-up: container-up

podman-down: CONTAINER_RUNTIME=podman
podman-down: container-down

docker-up: CONTAINER_RUNTIME=docker
docker-up: container-up

docker-down: CONTAINER_RUNTIME=docker
docker-down: container-down
