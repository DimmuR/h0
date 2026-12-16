#!/usr/bin/env -S python3 -I
"""Command line for h0_resources.py (a task's worktree, branch, database, stack); usage in its docstring or --help.

    python3 -I h0-resources.py [--ctx <_h0_context>] <command> ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_resources

if __name__ == "__main__":
    sys.exit(h0_resources.main(sys.argv[1:]))
