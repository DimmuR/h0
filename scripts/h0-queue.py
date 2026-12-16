#!/usr/bin/env -S python3 -I
"""Command line for h0_queue.py (the backlog and the machine's always-on queue); usage in its docstring or --help.

    python3 -I h0-queue.py [--ctx <_h0_context>] add|tell|resolve|remove|list|status|serve|drain|pause|resume|when|limit|tested|summary ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_queue

if __name__ == "__main__":
    sys.exit(h0_queue.main(sys.argv[1:]))
