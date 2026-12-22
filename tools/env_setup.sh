#!/usr/bin/env bash
# Setup script for the cloud environment that runs a Morning Fold (SETUP.md step 8).
# Paste it verbatim into the environment's setup script field: its result is cached, so every run
# starts with the packages and the headless browser in place.
# The paper's SessionStart hook (tools/session_start.sh) installs the same list when a session lacks it.
# The audio extra is not installed here (the hook installs it when reader.md has audio on, torch only for a German
# paper); its voice models are.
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
# model/TTS.json for each language's default voice; tests/test_session_start.py keeps the two in step). Only the
# languages in FOLD_VOICES (default en). Optional: without it, for another language or another voice, the session
# hook fetches the model in the background.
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
de pocket-german.safetensors 9fe42605604832349e3f495177bde56b77ae8fee73b2ed4b63236092ccde7621 https://huggingface.co/kyutai/pocket-tts-without-voice-cloning/resolve/a7056f505a4a8ca72d8b5fb1440071d6f1a35739/languages/german/model.safetensors
de pocket-german-tokenizer.json 2d77849811e3d1b6ae80e5b11b203f57e1847901104d8a0573b34f46f8dddb53 https://huggingface.co/kyutai/pocket-tts-without-voice-cloning/resolve/a7056f505a4a8ca72d8b5fb1440071d6f1a35739/languages/german/tokenizer.json
de juergen.safetensors 65104a25b2aa797c50b2cee555cb75deb6abba10169168b95857227a054126d1 https://huggingface.co/kyutai/pocket-tts-without-voice-cloning/resolve/a7056f505a4a8ca72d8b5fb1440071d6f1a35739/languages/german/embeddings/juergen.safetensors
MODELS
echo "morning-fold environment ready"
