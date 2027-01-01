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
# An update runs this suite from inside the reader's paper. The tools a test imports must read the example's settings,
# never that paper's (its language, its voice), so the home is set here, before any test file imports a tool.
os.environ["MORNING_FOLD_HOME"] = EXAMPLE


def tmp_home(test):
    """A copy of examples/instance in a temp dir, removed after the test; a dummy embedding model so `check` passes."""
    d = tempfile.mkdtemp(prefix="fold-test-")
    test.addCleanup(shutil.rmtree, d, True)
    home = os.path.join(d, "instance")
    shutil.copytree(EXAMPLE, home)
    os.makedirs(os.path.join(d, "model"))
    open(os.path.join(d, "model", "e5-small-int8.onnx"), "w").close()
    return home


def copy_engine(dest, only=(), src=ENGINE):
    """The engine's tracked files, as the working tree has them, into dest (only the top folders `only`, when given):
    never an untracked .work/, data/, venv or model, never a dangling link. Without git: a copy without those."""
    top = subprocess.run(["git", "-C", src, "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    r = subprocess.run(["git", "-C", src, "ls-files", "-z"], capture_output=True) \
        if top and os.path.realpath(top) == os.path.realpath(src) else None
    if r and r.returncode == 0 and r.stdout:
        for f in r.stdout.decode().split("\0"):
            p = os.path.join(src, f)
            if f and (not only or f.split("/")[0] in only) and os.path.isfile(p):     # a deleted file or a dangling link: no
                os.makedirs(os.path.dirname(os.path.join(dest, f)), exist_ok=True)
                shutil.copy2(p, os.path.join(dest, f))
        return dest
    skip = shutil.ignore_patterns(".git", ".work", "data", ".venv", "venv", "__pycache__", "*.onnx*")
    for d in only or [None]:
        shutil.copytree(os.path.join(src, d) if d else src, os.path.join(dest, d) if d else dest, ignore=skip,
                        ignore_dangling_symlinks=True, dirs_exist_ok=True)
    return dest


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
