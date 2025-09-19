@echo off
uvicorn xml_extractor.app:app --host 127.0.0.1 --port 8000 --reload
