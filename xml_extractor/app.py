"""FastAPI application and CLI entry point."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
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


@app.get("/browse")
async def browse_directory(path: str = "") -> JSONResponse:
    """Browse local filesystem for folder selection."""
    try:
        # Start from home directory if no path provided
        if not path:
            path = str(Path.home())

        current_path = Path(path).expanduser().resolve()

        # Security check: ensure path exists and is a directory
        if not current_path.exists():
            raise HTTPException(status_code=404, detail="Path does not exist")

        if not current_path.is_dir():
            current_path = current_path.parent

        # Get directories and files
        items = []
        try:
            for item in sorted(current_path.iterdir()):
                try:
                    is_dir = item.is_dir()
                    items.append({
                        "name": item.name,
                        "path": str(item),
                        "is_dir": is_dir,
                        "is_file": item.is_file() and item.suffix.lower() == '.xml' if not is_dir else False
                    })
                except (PermissionError, OSError):
                    # Skip items we can't access
                    continue
        except PermissionError:
            raise HTTPException(status_code=403, detail="Permission denied")

        # Get parent directory
        parent = str(current_path.parent) if current_path.parent != current_path else None

        return JSONResponse({
            "current": str(current_path),
            "parent": parent,
            "items": items
        })
    except Exception as exc:
        LOGGER.exception("Browse failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/run-upload")
async def run_upload(
    files: List[UploadFile] = File(...),
    output_path: str = Form(...),
    mapping_path: str = Form("config/mapping.json"),
    stop_on_error: str | None = Form(None),
) -> JSONResponse:
    """Run extraction on uploaded XML files."""
    temp_dir = None
    try:
        # Create temporary directory for uploaded files
        temp_dir = Path(tempfile.mkdtemp(prefix="xml_extractor_"))

        # Save uploaded files
        for upload_file in files:
            if not upload_file.filename:
                continue
            file_path = temp_dir / upload_file.filename
            with open(file_path, "wb") as f:
                content = await upload_file.read()
                f.write(content)

        # Run extraction
        options = ExtractionOptions(
            input_path=temp_dir,
            output_path=_resolve_path(output_path),
            mapping_path=_resolve_mapping(mapping_path),
            recursive=False,  # No need for recursion with uploads
            stop_on_error=bool(stop_on_error),
        )
        summary = run_extraction(options)
        return JSONResponse(summary.as_dict())
    except Exception as exc:
        LOGGER.exception("Upload extraction failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        # Clean up temporary directory
        if temp_dir and temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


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
