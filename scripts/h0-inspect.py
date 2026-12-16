#!/usr/bin/env -S python3 -I
"""Command line for h0_inspect.py (h0-inspect's report page, share archive and usage limits); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_inspect

if __name__ == "__main__":
    sys.exit(h0_inspect.main(sys.argv[1:]))
