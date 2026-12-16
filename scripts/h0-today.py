#!/usr/bin/env -S python3 -I
"""Command line for h0_today.py (what the user has to deal with today); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_today

if __name__ == "__main__":
    sys.exit(h0_today.main())
