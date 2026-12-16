import gc
import os
import sys
import unittest
import warnings

os.environ.setdefault("H0_TODAY_HOOK", "0")
_run = unittest.TestCase.run


def _run_closing(self, result=None):
    leaks = []
    hook = sys.unraisablehook

    def catch(u):
        if isinstance(u.exc_value, ResourceWarning):
            leaks.append(str(u.exc_value))
        else:
            hook(u)

    def check():
        gc.collect()
        if leaks:
            self.fail("left open: " + "; ".join(leaks))

    self.addCleanup(check)
    sys.unraisablehook = catch
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            return _run(self, result)
    finally:
        sys.unraisablehook = hook


if unittest.TestCase.run is not _run_closing:
    unittest.TestCase.run = _run_closing
