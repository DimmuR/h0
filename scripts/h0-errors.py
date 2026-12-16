#!/usr/bin/env -S python3 -I
"""Command line for h0_errors.py (bug signals from an error tracker); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_errors

if __name__ == "__main__":
    sys.exit(h0_errors.main())
