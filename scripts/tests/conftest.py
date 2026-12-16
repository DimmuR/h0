import os
import tempfile

_STATE = tempfile.TemporaryDirectory(prefix="h0-test-state-")
os.environ["XDG_STATE_HOME"] = _STATE.name
