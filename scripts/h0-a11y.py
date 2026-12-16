#!/usr/bin/env -S python3 -I
"""Command line for h0_a11y.py (h0-a11y's criteria catalogue, roll-ups and diffs); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_a11y

if __name__ == "__main__":
    sys.exit(h0_a11y.main(sys.argv[1:]))
