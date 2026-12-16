#!/usr/bin/env -S python3 -I
"""Command line for h0_smoke.py (smoke run of h0's lean flow on a tiny made-up project); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_smoke

if __name__ == "__main__":
    sys.exit(h0_smoke.main())
