#!/usr/bin/env -S python3 -I
"""Command line for h0_rules.py (a project's review rules, added and removed from data); usage in its docstring or --help."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_rules

if __name__ == "__main__":
    sys.exit(h0_rules.main())
