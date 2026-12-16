#!/usr/bin/env -S python3 -I
"""Command line for h0_artifacts.py (what h0 made on request, one list per project for h0-desk); usage in its
docstring or --help.

    python3 -I h0-artifacts.py [--ctx <_h0_context> | --machine] add|publish|remove|list|backfill ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_artifacts

if __name__ == "__main__":
    sys.exit(h0_artifacts.main())
