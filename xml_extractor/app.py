"""FastAPI application and CLI entry point."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .core.extractor import ExtractionOptions, run_extraction
from .core.logutil import LOG_FILE, configure_logging, get_logger

configure_logging()
LOGGER = get_logger(__name__)

app = FastAPI(title="XML Extractor", version="1.0.0")

BASE_DIR = Path(__file__).resolve().parent

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/run")
async def run(
    input_path: str = Form(...),
    output_path: str = Form(...),
    mapping_path: str = Form("config/mapping.json"),
    recursive: str | None = Form(None),
    stop_on_error: str | None = Form(None),
) -> JSONResponse:
    try:
        options = ExtractionOptions(
            input_path=_resolve_path(input_path),
            output_path=_resolve_path(output_path),
            mapping_path=_resolve_mapping(mapping_path),
            recursive=bool(recursive),
            stop_on_error=bool(stop_on_error),
        )
        summary = run_extraction(options)
        return JSONResponse(summary.as_dict())
    except Exception as exc:
        LOGGER.exception("Extraction failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/logs", response_class=PlainTextResponse)
async def logs() -> PlainTextResponse:
    if not LOG_FILE.exists():
        return PlainTextResponse("Log file not created yet.")
    content = LOG_FILE.read_text(encoding="utf-8", errors="ignore")
    lines = content.splitlines()[-300:]
    return PlainTextResponse("\n".join(lines))


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}


def _resolve_path(raw: str) -> Path:
    return Path(raw).expanduser().resolve()


def _resolve_mapping(raw: str) -> Path:
    path = _resolve_path(raw)
    if not path.exists():
        # fallback to project config directory
        candidate = BASE_DIR / raw
        if candidate.exists():
            return candidate
        raise FileNotFoundError(f"Mapping file not found: {raw}")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="XML Extractor CLI")
    parser.add_argument("--input", dest="input_path", required=True, help="Input folder")
    parser.add_argument("--output", dest="output_path", required=True, help="Output folder")
    parser.add_argument("--mapping", dest="mapping_path", default="config/mapping.json")
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--stop-on-error", action="store_true")
    args = parser.parse_args(argv)

    options = ExtractionOptions(
        input_path=_resolve_path(args.input_path),
        output_path=_resolve_path(args.output_path),
        mapping_path=_resolve_mapping(args.mapping_path),
        recursive=args.recursive,
        stop_on_error=args.stop_on_error,
    )
    summary = run_extraction(options)
    print(json.dumps(summary.as_dict(), indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry
    raise SystemExit(main())
