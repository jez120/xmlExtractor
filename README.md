# XML Extractor

A production-ready XML to Excel extraction tool with attachment handling and a
FastAPI-powered web interface. The extractor reads XML files, maps fields to an
Excel workbook, and optionally downloads base64 or locally referenced
attachments.

## Features

- Namespace-aware XPath extraction with configurable column types
- Single-row and repeat-row modes
- Idempotent Excel writer with manifest tracking to avoid duplicates
- Attachment extraction with MIME sniffing and local file resolution
- FastAPI web UI with live log viewer
- CLI interface mirroring the UI options
- Extensive logging written to `logs/xml_extractor.log`

## Installation

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows use: .venv\Scripts\activate
pip install -r requirements.txt
```

## Running the Web UI

```bash
uvicorn xml_extractor.app:app --host 127.0.0.1 --port 8000 --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and provide absolute paths
for the input folder, output folder, and optional mapping file (defaults to
`config/mapping.json`).

## Command Line Usage

```bash
python -m xml_extractor.app \
  --input "/absolute/path/to/xml" \
  --output "/absolute/path/to/export" \
  --mapping "config/mapping.json" \
  --recursive \
  --stop-on-error
```

All paths must be accessible to the current user. Attachments referenced via
`http`/`https` URLs are skipped by design—only local file paths and base64 data
are processed.

## Configuration

Mapping files are JSON documents validated by Pydantic. An example mapping is
provided at `xml_extractor/config/mapping.json` and demonstrates namespaces,
required columns, attachment settings, and formatting options.

## Sample Data

Example XML files live under `xml_extractor/samples`. Run the extractor with the
sample mapping and input folder to verify the pipeline end-to-end. Attachments
are saved beneath the configured output directory.

## Testing

```bash
pytest
```

The test suite covers both single-row and repeat-row extraction scenarios, as
well as idempotent re-runs.

## Logs and Manifest

Execution logs are written to `logs/xml_extractor.log`. A manifest file stored in
the output directory tracks processed row keys and attachment hashes to prevent
duplicate work in subsequent runs. Delete the manifest file to force a full
re-import.
