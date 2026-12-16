#!/usr/bin/env -S python3 -I
"""Command line for h0_helpers.py (a project's shared app-driving helpers); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_helpers

if __name__ == "__main__":
    sys.exit(h0_helpers.main())
