"""Renamed to tools/sync_snippets.py in 0.4.0; this name keeps working for one release."""
import os, runpy

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sync_snippets.py"), run_name="__main__")
