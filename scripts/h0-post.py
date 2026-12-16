#!/usr/bin/env -S python3 -I
"""Command line for h0_post.py (a change task's bundle and the user's go); usage in h0_post.py's docstring.

    python3 -I h0-post.py [--ctx <_h0_context>] prepare|check|show|send|review|log ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_post

if __name__ == "__main__":
    sys.exit(h0_post.main(sys.argv[1:]))
