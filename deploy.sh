#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INF_DIR="$ROOT/vision-api/inference"
MODELS_DIR="${MODELS_DIR:-$ROOT/vision-api/models-siglip2}"
GATEWAY_PORT="${GATEWAY_PORT:-8080}"
BACKEND_PORT="${BACKEND_PORT:-8081}"
INFERENCE_PORT="${INFERENCE_PORT:-8090}"
DEVICE="${DEVICE:-auto}"
OCR_BACKEND="${OCR_BACKEND:-}"

PIDS=()
BINS=()
cleanup() {
  for p in "${PIDS[@]}"; do [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null && kill "$p" 2>/dev/null || true; done
  wait 2>/dev/null || true
  for b in "${BINS[@]}"; do [[ -n "$b" ]] && rm -f "$b"; done
}

ensure_models() {
  if [[ ! -f "$MODELS_DIR/model-bundle.json" ]]; then
    echo "Export pretrained models first with bash deploy.sh export-models" >&2
    return 1
  fi
  OCR_BACKEND="${OCR_BACKEND:-rapidocr}"
}

start_vision() {
  ensure_models
  echo "-> Starting inference :$INFERENCE_PORT (device=$DEVICE, ocr=$OCR_BACKEND)..."
  MODELS_DIR="$MODELS_DIR" DEVICE="$DEVICE" OCR_BACKEND="$OCR_BACKEND" PORT="$INFERENCE_PORT" \
    uv run --project "$INF_DIR" python -m uvicorn --app-dir "$INF_DIR" app:app --host 127.0.0.1 --port "$INFERENCE_PORT" &
  PIDS+=($!)

  for _ in $(seq 1 40); do
    kill -0 "${PIDS[-1]}" 2>/dev/null || { echo "ERROR: inference exited" >&2; exit 1; }
    curl -fsS "http://127.0.0.1:$INFERENCE_PORT/healthz" >/dev/null 2>&1 && break
    sleep 0.5
  done
  curl -fsS "http://127.0.0.1:$INFERENCE_PORT/healthz" >/dev/null 2>&1 || { echo "ERROR: inference timeout" >&2; exit 1; }

  local bin; bin="$(mktemp)"; BINS+=("$bin")
  (cd "$ROOT/vision-api" && go build -o "$bin" .)
  echo "-> Starting gateway :$GATEWAY_PORT..."
  PORT="$GATEWAY_PORT" SIDECAR_WS_URL="ws://127.0.0.1:$INFERENCE_PORT/ws/infer" "$bin" &
  PIDS+=($!)
  for _ in $(seq 1 40); do
    kill -0 "${PIDS[-1]}" 2>/dev/null || { echo "ERROR: gateway exited" >&2; return 1; }
    curl -fsS "http://127.0.0.1:$GATEWAY_PORT/healthz" >/dev/null 2>&1 && return
    sleep 0.5
  done
  echo "ERROR: gateway readiness timeout" >&2
  return 1
}

start_backend() {
  local bin; bin="$(mktemp)"; BINS+=("$bin")
  (cd "$ROOT/backend" && CGO_ENABLED=1 go build -o "$bin" .)
  echo "-> Starting backend :$BACKEND_PORT..."
  (cd "$ROOT/backend" && PORT="$BACKEND_PORT" LOCAL_GATEWAY_URL="${LOCAL_GATEWAY_URL:-http://127.0.0.1:$GATEWAY_PORT}" "$bin") &
  PIDS+=($!)
}

case "${1:-local}" in
  local)   trap cleanup EXIT INT TERM; start_vision; start_backend; wait -n ;;
  vision)  trap cleanup EXIT INT TERM; start_vision; wait -n ;;
  backend) trap cleanup EXIT INT TERM; start_backend; wait -n ;;
  docker)  ensure_models; export DEVICE OCR_BACKEND MODELS_DIR; docker compose -f "$ROOT/docker-compose.yml" up --build -d ;;
  down)    docker compose -f "$ROOT/docker-compose.yml" down ;;
  test)
    (cd "$ROOT/backend" && CGO_ENABLED=1 go vet ./... && CGO_ENABLED=1 go test -race -v .)
    (cd "$ROOT/vision-api" && go vet ./... && go test -race -v .)
    (cd "$INF_DIR" && uv run ruff check .)
    (cd "$INF_DIR" && uv run python -m pytest test_infer.py -v)
    ;;
  models)
    MODELS_DIR="$ROOT/tmp/fixture-models"
    uv run --project "$INF_DIR" python "$INF_DIR/test_infer.py" --output-dir "$MODELS_DIR"
    ;;
  export-models)
    PYTHONUNBUFFERED=1 uv run --no-project --python 3.12 \
      --with "torch @ https://download.pytorch.org/whl/cpu/torch-2.6.0%2Bcpu-cp312-cp312-linux_x86_64.whl" \
      --with transformers==4.57.6 --with gliclass==0.1.17 --with onnx==1.23.2 \
      --with onnxruntime==1.32.0 --with sentencepiece==0.2.1 --with pillow==11.3.0 \
      python "$INF_DIR/export_models.py" --output-dir "$MODELS_DIR"
    ;;
  *)
    echo "Usage: ./deploy.sh [local|vision|backend|docker|down|test|models|export-models]" >&2
    exit 1
    ;;
esac
