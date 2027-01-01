#!/usr/bin/env bash
# The paper's SessionStart hook, cloud sessions only. `instance.py hook` writes the paper's .claude/settings.json,
# whose one stable line checks the engine submodule out at its committed commit (new session, or missing), then runs this.
# Installs what this engine needs and the environment's cached setup lacks, and writes .work/session_start.json
# for the run log; output goes to .work/session_start.log. Always exits 0: a failure is recorded, never blocking.
[ "${CLAUDE_CODE_REMOTE:-}" = "true" ] || exit 0
# The hook starts it in the paper; CLAUDE_PROJECT_DIR is the folder above when a second repository is attached.
[ -e reader.md ] || cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
mkdir -p .work || exit 0
exec >.work/session_start.log 2>&1
py() { python3 -c "import sys; sys.path.insert(0, 'engine/tools'); $1"; }

engine=true
case "$(git submodule status engine 2>/dev/null)" in -*|"") engine=false ;; esac

# Only what is missing: pip skips what is there; the browser only when Playwright has none (env_setup.sh's list).
core=present
if ! python3 -c "import numpy, onnxruntime, tokenizers, requests, feedparser, trafilatura, pymupdf, faster_whisper, av, playwright"; then
  core=installed
  python3 -m pip install --break-system-packages -q -r engine/requirements.txt playwright || core=failed
  if ! python3 -c "import os, sys; from playwright.sync_api import sync_playwright as s; p = s().start(); sys.exit(not os.path.exists(p.chromium.executable_path))"; then
    python3 -m playwright install --with-deps chromium || python3 -m playwright install chromium || core=failed
  fi
fi

# speak.py install adds Pocket TTS and torch (CPU only) only for a German paper; missing_extra() asks for them likewise.
audio=off
if [ "$(py 'import paths, speak; print(paths.cfg("audio") == "on" and speak.base_lang(paths.cfg("language")) in speak.SPEC["languages"])' || echo True)" = "True" ]; then
  audio=present
  if ! py 'import speak; sys.exit(1 if speak.missing_extra() else 0)'; then
    if python3 engine/tools/speak.py install; then audio=installed; else audio=failed; fi
  fi
fi

# The voice model, in the background: the run speaks it about a quarter of an hour later, so the download costs the
# run no time. speak.py skips files already in the cache and checks each by its sha256.
voice=off
if [ "$audio" = present ] || [ "$audio" = installed ]; then
  voice=fetching
  lang="$(py 'import paths, speak; print(speak.base_lang(paths.cfg("language")))')"
  detach=""; command -v setsid >/dev/null && detach=setsid
  nohup $detach python3 engine/tools/speak.py models --download "${lang:-en}" >.work/voice_model.log 2>&1 </dev/null &
fi

# The search vectors, in the background too: a cache no clone carries (about a minute for 16,000 records). A search or
# write that comes first waits for it (graph.py's lock).
vectors=off
if [ "$engine" = true ] && [ "$core" != failed ] && [ -s graph/nodes.jsonl ]; then
  vectors=building
  detach=""; command -v setsid >/dev/null && detach=setsid
  nohup $detach python3 engine/tools/graph.py reindex --new >.work/vectors.log 2>&1 </dev/null &
fi

printf '{"python": "%s", "engine_initialised": %s, "core_installed": "%s", "audio_extra": "%s", "voice_model": "%s", "vectors": "%s", "seconds": %d}\n' \
  "$(python3 -c 'import platform; print(platform.python_version())')" "$engine" "$core" "$audio" "$voice" "$vectors" "$SECONDS" \
  >.work/session_start.json
exit 0
