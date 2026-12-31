#!/usr/bin/env python3
"""Repository-local entry point for the shared image text inspector."""

from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).resolve().parents[2] / "tools" / "see_image.py"), run_name="__main__")
