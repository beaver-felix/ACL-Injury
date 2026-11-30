#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

PORT="${PORT:-8080}"
INFERENCE_PORT="${INFERENCE_PORT:-8090}"
MODELS_DIR="${MODELS_DIR:-$ROOT/models}"
DEVICE="${DEVICE:-auto}"
OCR_BACKEND="${OCR_BACKEND:-}"

ensure_models() {
  if [[ ! -f "$MODELS_DIR/vision_scam.onnx" || ! -f "$MODELS_DIR/text_scam.onnx" || ! -f "$MODELS_DIR/tokenizer.json" ]]; then
    echo "-> No ONNX models found in $MODELS_DIR; generating offline test bundle..."
    uv run --project "$ROOT/inference" python "$ROOT/inference/gen_test_onnx.py" --output-dir "$MODELS_DIR"
    OCR_BACKEND="${OCR_BACKEND:-fixture}"
  else
    OCR_BACKEND="${OCR_BACKEND:-rapidocr}"
  fi
}

cmd_local() {
  ensure_models
  echo "-> Starting Python ONNX sidecar on 127.0.0.1:$INFERENCE_PORT (device=$DEVICE, ocr=$OCR_BACKEND)..."
  MODELS_DIR="$MODELS_DIR" DEVICE="$DEVICE" OCR_BACKEND="$OCR_BACKEND" PORT="$INFERENCE_PORT" \
    uv run --project "$ROOT/inference" python -m uvicorn --app-dir "$ROOT/inference" app:app \
      --host 127.0.0.1 --port "$INFERENCE_PORT" &
  SIDECAR_PID=$!
  GW_PID=""
  GW_BIN=""

  cleanup() {
    for pid in "$GW_PID" "$SIDECAR_PID"; do
      if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
      fi
    done
    wait 2>/dev/null || true
    [[ -n "$GW_BIN" ]] && rm -f "$GW_BIN"
  }
  trap cleanup EXIT INT TERM

  echo "-> Waiting for sidecar /healthz..."
  for _ in $(seq 1 40); do
    if ! kill -0 "$SIDECAR_PID" 2>/dev/null; then
      echo "ERROR: inference sidecar exited unexpectedly" >&2
      exit 1
    fi
    if curl -fsS "http://127.0.0.1:$INFERENCE_PORT/healthz" >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done

  if ! curl -fsS "http://127.0.0.1:$INFERENCE_PORT/healthz" >/dev/null 2>&1; then
    echo "ERROR: inference sidecar did not become ready in time" >&2
    exit 1
  fi

  GW_BIN="$(mktemp)"
  go build -o "$GW_BIN" ./gateway
  echo "-> Starting Go HTTP gateway on :$PORT (WS -> ws://127.0.0.1:$INFERENCE_PORT/ws/infer)..."
  PORT="$PORT" SIDECAR_WS_URL="ws://127.0.0.1:$INFERENCE_PORT/ws/infer" "$GW_BIN" &
  GW_PID=$!
  wait "$GW_PID"
}

cmd_docker() {
  ensure_models
  export DEVICE OCR_BACKEND
  echo "-> Building and starting stack via Docker Compose (device=$DEVICE, ocr=$OCR_BACKEND)..."
  docker compose up --build -d
  echo "-> Running. Check health: curl http://127.0.0.1:$PORT/healthz"
}

cmd_down() {
  docker compose down
}

cmd_test() {
  echo "-> Running Go checks..."
  go vet ./...
  go test -race -v ./gateway
  echo "-> Running Python checks..."
  uv run --project "$ROOT/inference" ruff check "$ROOT/inference"
  uv run --project "$ROOT/inference" python -m pytest "$ROOT/inference/test_infer.py" -v
}

cmd_models() {
  uv run --project "$ROOT/inference" python "$ROOT/inference/gen_test_onnx.py" --output-dir "$MODELS_DIR"
}

cmd_export_models() {
  uv run --no-project --python 3.12 \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    --index-strategy unsafe-best-match \
    --with torch --with transformers --with onnx --with sentencepiece --with protobuf --with pillow \
    python "$ROOT/inference/export_models.py" --output-dir "$MODELS_DIR"
}

cmd_help() {
  cat <<EOF
Usage: ./deploy.sh [command]

Commands:
  local          Run sidecar + Go gateway locally (default; uses models/ or generates test ONNX)
  docker         Build and start both containers with Docker Compose
  down           Stop Docker Compose containers
  test           Run Go (vet + race tests) and Python (ruff + pytest) checks
  export-models  Download & export real pretrained CLIP + multilingual-MiniLM ONNX models
  models         Generate deterministic offline ONNX test bundle into models/
  help           Show this message
EOF
}

case "${1:-local}" in
  local)         cmd_local ;;
  docker)        cmd_docker ;;
  down)          cmd_down ;;
  test)          cmd_test ;;
  export-models) cmd_export_models ;;
  models)        cmd_models ;;
  help|-h|--help) cmd_help ;;
  *)
    echo "Unknown command: $1" >&2
    cmd_help >&2
    exit 1
    ;;
esac
