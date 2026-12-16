#!/usr/bin/env -S python3 -I
"""Command line for h0_appmap.py (the app map and the behaviour spec); usage in its docstring or --help.

    python3 -I h0-appmap.py [--ctx <_h0_context>] <command> ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_appmap

if __name__ == "__main__":
    sys.exit(h0_appmap.main())
