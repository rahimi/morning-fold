#!/usr/bin/env bash
# The paper's SessionStart hook, cloud sessions only. `instance.py hook` writes the paper's .claude/settings.json,
# whose one stable line checks the engine submodule out (at its committed commit) when it is missing, then runs this.
# Installs what this engine needs and the environment's cached setup lacks, and writes .work/session_start.json
# for the run log; output goes to .work/session_start.log. Always exits 0: a failure is recorded, never blocking.
[ "${CLAUDE_CODE_REMOTE:-}" = "true" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
mkdir -p .work || exit 0
exec >>.work/session_start.log 2>&1
py() { python3 -c "import sys; sys.path.insert(0, 'engine/tools'); $1"; }

engine=true
case "$(git submodule status engine 2>/dev/null)" in -*|"") engine=false ;; esac

core=present
if ! python3 -c "import numpy, onnxruntime, tokenizers, requests, feedparser, trafilatura, pymupdf, faster_whisper, av, playwright"; then
  if bash engine/tools/env_setup.sh; then core=installed; else core=failed; fi
fi

audio=off
if [ "$(py 'import paths; print(paths.cfg("audio"))' || echo on)" = "on" ]; then
  audio=present
  if ! py 'import speak; sys.exit(1 if speak.missing_extra() else 0)'; then
    if python3 engine/tools/speak.py install; then audio=installed; else audio=failed; fi
  fi
fi

printf '{"python": "%s", "engine_initialised": %s, "core_installed": "%s", "audio_extra": "%s", "seconds": %d}\n' \
  "$(python3 -c 'import platform; print(platform.python_version())')" "$engine" "$core" "$audio" "$SECONDS" \
  >.work/session_start.json
exit 0
