"""Pytest plugin: one guard removed in memory for this test process, the file on disk untouched.

Loaded by guard_runs.py with `-p h0_guard_switch`. H0_GUARD_SPEC names a JSON file of guards
({id: {file, old, new}}), H0_GUARD the one to apply. When the module whose source is `file` is
imported, its source is compiled with `old` replaced by `new`; `<H0_GUARD_OUT>/<id>.applied`
records that the guard was reached. A test that runs the guarded module in a Python subprocess
(a .py file in its command, or Python started with -m or -c naming the module) runs the file as
it is on disk, out of this switch's reach: `<H0_GUARD_OUT>/<id>.subprocess` records that, so a
pass doesn't count as survived. Inline code that never names the module (`python -c 'print(1)'`)
cannot load it and does not count.
"""

import importlib.abc
import importlib.machinery
import json
import os
import pathlib
import re
import shlex
import sys

SPAWNS = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn")
MODULE = ""


class _Loader(importlib.machinery.SourceFileLoader):
    def __init__(self, fullname, path, guard):
        super().__init__(fullname, path)
        self.guard = guard

    def get_code(self, fullname):
        """The module compiled with the guard's `old` text replaced by `new`; marks the guard as reached."""
        source = pathlib.Path(self.path).read_text(encoding="utf-8")
        code = compile(source.replace(self.guard["old"], self.guard["new"], 1), self.path, "exec", dont_inherit=True)
        out = os.environ.get("H0_GUARD_OUT")
        if out:
            pathlib.Path(out, f"{os.environ['H0_GUARD']}.applied").write_text(fullname + "\n", encoding="utf-8")
        return code


class _Finder(importlib.abc.MetaPathFinder):
    def __init__(self, guard):
        self.guard = guard
        self.target = os.path.realpath(guard["file"])

    def find_spec(self, fullname, path, target=None):
        """The normal spec with the guard-switching loader, only for the module whose file is the guard's."""
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is None or not spec.origin or os.path.realpath(spec.origin) != self.target:
            return None
        spec.loader = _Loader(fullname, spec.origin, self.guard)
        return spec


def _runs_module_from_disk(event, args, module):
    """Whether an audited spawn could run the guarded module as it is on disk: a Python file in its
    command (whose imports may reach the module), or Python started with -m or -c naming the module."""
    cmd = args[0] if event == "os.system" else args[1]
    words = shlex.split(os.fsdecode(cmd)) if isinstance(cmd, (str, bytes)) else [os.fsdecode(w) for w in cmd or ()]
    if event != "os.system" and args[0]:
        words.append(os.fsdecode(args[0]))
    if any(w.endswith(".py") for w in words):
        return True
    if not any(os.path.basename(w).startswith("python") for w in words):
        return False
    return bool(module) and any(re.search(rf"\b{re.escape(module)}\b", w) for w in words)


def _spawn_hook(event, args):
    if event not in SPAWNS or not os.environ.get("H0_GUARD_OUT"):
        return
    try:
        hit = _runs_module_from_disk(event, args, MODULE)
    except (TypeError, ValueError, IndexError):
        hit = True
    if hit:
        pathlib.Path(os.environ["H0_GUARD_OUT"], f"{os.environ['H0_GUARD']}.subprocess").write_text(
            event + "\n", encoding="utf-8")


def _install():
    gid, spec_path = os.environ.get("H0_GUARD"), os.environ.get("H0_GUARD_SPEC")
    if not gid or not spec_path:
        return
    with open(spec_path, encoding="utf-8") as f:
        guard = json.load(f)[gid]
    global MODULE
    MODULE = os.path.splitext(os.path.basename(guard["file"]))[0]
    sys.meta_path.insert(0, _Finder(guard))
    sys.addaudithook(_spawn_hook)


_install()
