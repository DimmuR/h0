#!/usr/bin/env -S python3 -I
"""Command line for h0_export.py (export and import a project's h0 context); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_export

if __name__ == "__main__":
    sys.exit(h0_export.main())
