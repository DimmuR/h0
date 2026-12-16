#!/usr/bin/env -S python3 -I
"""Command line for h0_mailbox.py (outbox delivery, mailbox read and marks); usage in its docstring or --help.

    python3 -I h0-mailbox.py [--ctx <_h0_context>] deliver|read|mark|pending ...
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import h0_mailbox

if __name__ == "__main__":
    sys.exit(h0_mailbox.main(sys.argv[1:]))
