#!/usr/bin/env bash
# Setup script for the cloud environment that runs a Morning Fold (SETUP.md step 8).
# Paste it verbatim into the environment's setup script field: its result is cached, so every run
# starts with the packages and the headless browser in place.
# The paper's SessionStart hook (tools/session_start.sh) installs the same list when a session lacks it.
# The audio extra is not installed here (the hook installs it when reader.md has audio on); its voice models are.
# Engine maintainers: keep the package list in step with requirements.txt.
set -euo pipefail

python3 -m pip install --break-system-packages -q \
  numpy onnxruntime tokenizers requests feedparser trafilatura pymupdf faster-whisper "av==15.1.0" playwright

# Chromium for sources that block plain requests; --with-deps needs root, plain install works without.
python3 -m playwright install --with-deps chromium || python3 -m playwright install chromium

# The Whisper model (about 1.6 GB) is not preloaded: the cached setup must finish within about 5 minutes,
# so runs download it on first use. Change the 0 below to 1 only if this script still finishes in time.
if [ "${FOLD_PRELOAD_WHISPER:-0}" = "1" ]; then
  python3 -c "from faster_whisper import WhisperModel; WhisperModel('${FOLD_WHISPER_MODEL:-large-v3-turbo}', device='cpu', compute_type='int8')"
fi

# The voice models of the audio edition, into the cache speak.py reads, each checked by its sha256 (the pins of
# model/TTS.json; tests/test_session_start.py keeps the two in step). Only the languages in FOLD_VOICES (default
# en). Optional: without it, or for another language, the session hook fetches the model in the background.
voices="${FOLD_VOICES:-en}"
cache="${MORNING_FOLD_TTS_CACHE:-$HOME/.cache/morning-fold/tts}"
pinned() { [ -f "$1" ] && [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]; }
while read -r lang name sha url; do
  case " $voices " in *" $lang "*) ;; *) continue ;; esac
  mkdir -p "$cache/$lang" || continue; f="$cache/$lang/$name"
  if pinned "$f" "$sha"; then continue; fi
  if curl -fsSL --retry 2 "$url" -o "$f.part" && pinned "$f.part" "$sha"; then mv "$f.part" "$f"
  else rm -f "$f.part"; echo "voice model $lang/$name not cached; the run downloads it"; fi
done <<'MODELS'
en kokoro-v1.0.int8.onnx 6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx
en voices-v1.0.bin bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
de kokoro-martin.onnx c302f1d8bc7adf40a842cb550e18c39a5026bdb1afdd29dbb700b501cb49276b https://huggingface.co/Godelaune/Kokoro-82M-ONNX-German-Martin/resolve/a1cba7fbf0e72fbae38f0a3a48ce0dc8e6077804/kokoro-martin.onnx
de voices-martin.npz 5b9c8553398d7abf67498ce500c186cefaa7b68fed3e3d415da5380670105acd https://huggingface.co/Godelaune/Kokoro-82M-ONNX-German-Martin/resolve/a1cba7fbf0e72fbae38f0a3a48ce0dc8e6077804/voices-martin.npz
MODELS
echo "morning-fold environment ready"
