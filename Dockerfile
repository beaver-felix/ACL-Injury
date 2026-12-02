# syntax=docker/dockerfile:1
FROM golang:1.26-bookworm AS backend-build
WORKDIR /src
RUN apt-get update && apt-get install -y --no-install-recommends gcc g++ && rm -rf /var/lib/apt/lists/*
COPY backend/go.mod backend/go.sum ./
RUN go mod download
COPY backend/*.go ./
RUN CGO_ENABLED=1 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/backend .

FROM debian:bookworm-slim AS backend
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=backend-build /out/backend /usr/local/bin/antiscam-backend
COPY chrome-ext/scan.html chrome-ext/scan.js chrome-ext/scan.css /app/web/
RUN useradd -u 10001 -m antiscam && mkdir -p /data && chown antiscam /data
USER antiscam
ENV WEB_DIR=/app/web
ENV PORT=8081 USERS_DB_PATH=/data/users.duckdb GATEWAYS_DB_PATH=/data/gateways.duckdb
EXPOSE 8081
ENTRYPOINT ["/usr/local/bin/antiscam-backend"]

FROM golang:1.26-alpine AS gateway-build
WORKDIR /src
COPY vision-api/go.mod vision-api/go.sum ./
RUN go mod download
COPY vision-api/*.go ./
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/gateway .

FROM gcr.io/distroless/static-debian12:nonroot AS gateway
COPY --from=gateway-build /out/gateway /antiscam
EXPOSE 8080
USER nonroot:nonroot
ENTRYPOINT ["/antiscam"]

FROM python:3.12-slim AS inference
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 libgl1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY vision-api/inference/pyproject.toml vision-api/inference/uv.lock ./
RUN uv sync --frozen --no-dev
COPY vision-api/inference/app.py ./
RUN useradd -u 10001 -m antiscam
USER antiscam
ENV PORT=8090 MODELS_DIR=/app/models DEVICE=auto OCR_BACKEND=rapidocr
EXPOSE 8090
CMD ["/app/.venv/bin/uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8090"]
