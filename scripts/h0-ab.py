#!/usr/bin/env -S python3 -I
"""Command line for h0_ab.py (A/B of two h0 versions on the same refined tasks); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_ab

if __name__ == "__main__":
    sys.exit(h0_ab.main())
