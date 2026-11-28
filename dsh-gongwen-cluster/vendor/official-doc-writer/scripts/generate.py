#!/usr/bin/env python3
"""Thin entry point; all paths are resolved relative to this file, not the working directory."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from official_doc_writer.cli import generate_main
if __name__ == "__main__":
    raise SystemExit(generate_main())
