#!/usr/bin/env -S python3 -I
"""Command line for h0_task.py (task.json state); usage in h0_task.py's docstring or --help.

    python3 -I h0-task.py [--ctx <_h0_context>] <command> ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_task

if __name__ == "__main__":
    sys.exit(h0_task.main(sys.argv[1:]))
