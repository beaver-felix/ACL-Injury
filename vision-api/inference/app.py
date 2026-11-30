"""Thin FastAPI WebSocket ONNX/RapidOCR inference sidecar (orjson, RAM-only)."""

from __future__ import annotations

import asyncio
import io
import logging
import os
import time
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import numpy as np
import orjson
from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from PIL import Image, UnidentifiedImageError
from starlette.websockets import WebSocketState

from models import FIXTURE_TEXT_KEY, InferenceRuntime

logger = logging.getLogger(__name__)


def parse_frame(data: bytes) -> tuple[str, str, str, bytes]:
    if len(data) < 4:
        raise ValueError("malformed frame: too short")
    hlen = int.from_bytes(data[:4], "big")
    if hlen <= 0 or 4 + hlen > len(data):
        raise ValueError("malformed frame: bad header length")
    try:
        hdr = orjson.loads(data[4 : 4 + hlen])
    except orjson.JSONDecodeError as exc:
        logger.debug("Invalid header JSON: %s", exc)
        raise ValueError("malformed frame: invalid JSON header") from exc
    if not isinstance(hdr, dict):
        raise ValueError("malformed frame: header must be object")
    img = data[4 + hlen :]
    if not img:
        raise ValueError("invalid image payload: empty")
    return (
        str(hdr.get("id", "")),
        str(hdr.get("surface_type") or "unknown"),
        str(hdr.get("history_text") or ""),
        img,
    )


def decode_ram(raw: bytes) -> tuple[np.ndarray, str | None]:
    buf = io.BytesIO(raw)
    try:
        with Image.open(buf) as im:
            ftxt = im.info.get(FIXTURE_TEXT_KEY)
            rgb = np.array(im.convert("RGB"), dtype=np.uint8, copy=True)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        logger.debug("Image decode failed: %s", type(exc).__name__)
        raise ValueError("invalid image payload") from exc
    finally:
        buf.close()
    return rgb, ftxt if isinstance(ftxt, str) else None


def create_app(
    *,
    models_dir: str | Path | None = None,
    device: str | None = None,
    ocr_backend: str | None = None,
    max_concurrent: int = 8,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        mdir = Path(
            models_dir if models_dir is not None else os.environ.get("MODELS_DIR", "models")
        )
        dev = device if device is not None else os.environ.get("DEVICE", "auto")
        ocr = ocr_backend if ocr_backend is not None else os.environ.get("OCR_BACKEND", "rapidocr")

        rt = InferenceRuntime(mdir, device=dev, ocr_backend=ocr)
        rt.warmup()
        pool = ThreadPoolExecutor(
            max_workers=max(4, max_concurrent * 2), thread_name_prefix="infer"
        )
        application.state.rt = rt
        application.state.pool = pool
        application.state.sem = asyncio.Semaphore(max_concurrent)
        application.state.ready = True
        try:
            yield
        finally:
            application.state.ready = False
            pool.shutdown(wait=True)

    application = FastAPI(title="antiscam-inference", lifespan=lifespan)
    application.state.ready = False
    application.state.rt = None
    application.state.pool = None
    application.state.sem = None

    @application.get("/healthz")
    async def healthz() -> Response:
        rt: InferenceRuntime | None = application.state.rt
        ok = bool(application.state.ready and rt is not None)
        body = {
            "status": "ok" if ok else "starting",
            "models_ready": ok,
            "device": rt.device if rt else "cpu",
        }
        return Response(
            content=orjson.dumps(body),
            status_code=200 if ok else 503,
            media_type="application/json",
        )

    @application.websocket("/ws/infer")
    async def ws_infer(ws: WebSocket) -> None:
        rt: InferenceRuntime | None = application.state.rt
        pool: ThreadPoolExecutor | None = application.state.pool
        sem: asyncio.Semaphore | None = application.state.sem
        if not application.state.ready or rt is None or pool is None or sem is None:
            await ws.accept()
            await ws.close(code=1013, reason="models warming up")
            return

        await ws.accept()
        send_lock = asyncio.Lock()
        tasks: set[asyncio.Task[None]] = set()

        async def send_reply(payload: dict[str, Any]) -> None:
            raw = orjson.dumps(payload)
            async with send_lock:
                if ws.client_state != WebSocketState.CONNECTED:
                    return
                try:
                    await ws.send_bytes(raw)
                except (WebSocketDisconnect, RuntimeError) as exc:
                    logger.debug("WS send skipped after disconnect: %s", exc)

        async def handle_frame(frame: bytes) -> None:
            t0 = time.perf_counter()
            req_id = ""
            try:
                req_id, surface, hist, img_bytes = parse_frame(frame)
            except ValueError as exc:
                await send_reply({"id": req_id, "ok": False, "error": str(exc)})
                return
            finally:
                frame = b""

            try:
                async with sem:
                    loop = asyncio.get_running_loop()
                    try:
                        rgb, ftxt = await loop.run_in_executor(pool, decode_ram, img_bytes)
                    except ValueError as exc:
                        await send_reply({"id": req_id, "ok": False, "error": str(exc)})
                        return
                    finally:
                        img_bytes = b""

                    def run_ocr() -> tuple[list[Any], str, float]:
                        ts = time.perf_counter()
                        b, t = rt.ocr.extract(rgb, ftxt)
                        return b, t, (time.perf_counter() - ts) * 1000.0

                    def run_vis() -> tuple[list[float], float]:
                        ts = time.perf_counter()
                        return rt.predict_vision(rgb), (time.perf_counter() - ts) * 1000.0

                    (blocks, full_txt, ocr_ms), (v_probs, vis_ms) = await asyncio.gather(
                        loop.run_in_executor(pool, run_ocr),
                        loop.run_in_executor(pool, run_vis),
                    )

                    ts = time.perf_counter()
                    t_probs, has_ocr = await loop.run_in_executor(
                        pool, rt.score_text_and_blocks, surface, full_txt, hist, blocks, v_probs
                    )
                    txt_ms = (time.perf_counter() - ts) * 1000.0
                    tot_ms = (time.perf_counter() - t0) * 1000.0

                await send_reply(
                    {
                        "id": req_id,
                        "ok": True,
                        "vision_probs": v_probs,
                        "text_probs": t_probs,
                        "has_ocr_text": has_ocr,
                        "ocr_full_text": full_txt,
                        "ocr_blocks": [b.to_dict() for b in blocks],
                        "latency_ms": {
                            "ocr": round(ocr_ms, 2),
                            "vision": round(vis_ms, 2),
                            "text": round(txt_ms, 2),
                            "total": round(tot_ms, 2),
                        },
                    }
                )
            except asyncio.CancelledError:
                logger.debug("Cancelled infer task id=%s", req_id)
                raise
            except Exception as exc:
                logger.warning("Inference error id=%s: %s", req_id, type(exc).__name__)
                await send_reply({"id": req_id, "ok": False, "error": "internal inference error"})

        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                raw = msg.get("bytes")
                coro = (
                    handle_frame(raw)
                    if raw is not None
                    else send_reply({"id": "", "ok": False, "error": "expected binary frame"})
                )
                task = asyncio.create_task(coro)
                del raw
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except WebSocketDisconnect:
            logger.debug("WS client disconnected.")
        finally:
            for t in list(tasks):
                t.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

    return application


app = create_app()
