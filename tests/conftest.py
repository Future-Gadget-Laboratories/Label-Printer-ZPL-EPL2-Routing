"""Test setup for the ZPL tools.

zpl_core imports win32print at module load, and that module only exists on
Windows. The tests never reach a real spooler: each test swaps in a mock via
monkeypatch, so a placeholder module is enough for the import to succeed.
"""
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import win32print
except ImportError:
    # Use a placeholder only when the real Windows module is unavailable.
    sys.modules["win32print"] = types.ModuleType("win32print")
