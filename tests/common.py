"""Shared helpers: the engine root, a throwaway copy of the fictional example instance, a tool runner."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ENGINE, "examples", "instance")
FIXTURES = os.path.join(ENGINE, "tests", "fixtures")
MODELS = os.environ.get("FOLD_TEST_MODELS") == "1"     # tests that need the TTS models and the audio extra


def tmp_home(test):
    """A copy of examples/instance in a temp dir, removed after the test; a dummy embedding model so `check` passes."""
    d = tempfile.mkdtemp(prefix="fold-test-")
    test.addCleanup(shutil.rmtree, d, True)
    home = os.path.join(d, "instance")
    shutil.copytree(EXAMPLE, home)
    os.makedirs(os.path.join(d, "model"))
    open(os.path.join(d, "model", "e5-small-int8.onnx"), "w").close()
    return home


def run(tool, *args, home=EXAMPLE, env=None, check=False):
    """Runs tools/<tool> with the instance as HOME (read-only use of the example, or a tmp_home); returns the result."""
    up = os.path.dirname(home)
    own = {} if home == EXAMPLE else {"MORNING_FOLD_MODEL": os.path.join(up, "model"), "MORNING_FOLD_WORK": os.path.join(up, "work")}
    e = {**os.environ, "MORNING_FOLD_HOME": home, **own, **(env or {})}
    r = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", tool), *args], cwd=home, env=e,
                       capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(f"{tool} {args} exit {r.returncode}: {r.stdout[-800:]}{r.stderr[-800:]}")
    return r


def run_json(tool, *args, **kw):
    return json.loads(run(tool, *args, check=True, **kw).stdout)
