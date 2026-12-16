#!/usr/bin/env -S python3 -I
"""Command line for h0_checks.py (a task's acceptance checks); usage in h0_checks.py's docstring or --help.

    python3 -I h0-checks.py [--ctx <_h0_context>] run|lint <id> ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_checks

if __name__ == "__main__":
    sys.exit(h0_checks.main(sys.argv[1:]))
