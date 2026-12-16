#!/usr/bin/env -S python3 -I
"""Command line for h0_report.py (the task report page); usage in h0_report.py's docstring or --help.

    python3 -I h0-report.py [--ctx <_h0_context>] <task | issue | roadmap id> [-o <page.html>]
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_report

if __name__ == "__main__":
    sys.exit(h0_report.main(sys.argv[1:]))
