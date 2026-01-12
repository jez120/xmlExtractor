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
- FastAPI web UI with:
  - **Folder Browser** - Navigate your filesystem to select input/output folders
  - **File Upload** - Drag & drop or select XML files directly from your browser
  - Live log viewer with real-time updates
  - Two modes: Folder Mode (process entire directories) and Upload Mode (process individual files)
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
# Or use the provided script:
./run.sh   # Linux/Mac
run.bat    # Windows
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.

### Web UI Modes

**Folder Mode (Default)**
- Click "Browse" buttons to navigate your filesystem and select folders
- Choose input folder containing XML files
- Choose output folder where Excel files will be saved
- Enable "Recursive" to process subdirectories
- Click "Run Extraction" to process all XML files

**Upload Mode**
- Switch to the "📤 Upload Files" tab
- Drag & drop XML files or click to select
- Click "Browse" to select output folder
- Click "Run Extraction" to process uploaded files
- Files are temporarily stored and cleaned up after processing

Both modes support:
- Custom mapping file configuration
- Stop on error option
- Live log viewing with real-time updates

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
