# Demo assistant

A desktop voice assistant for Hyprland built on intentgate. It is an example, not part of the package.
Run the commands from the repository root. Without `--execute` it only prints what it would do.

```sh
python3 -m examples.demo                         # type requests; dry run: prints what it would do
python3 -m examples.demo --execute               # really runs the tools
python3 -m examples.demo -c "start a timer"      # one turn
python3 -m examples.demo --write-config          # writes ~/.config/intentgate/config.json to edit
```

- Tools: 19 built-in Hyprland desktop tools (`examples/demo/builtin.py`) plus any MCP servers in the config
  (default: echomusic as `music_*`, whensaid as `recordings_*`). It has no shell tool, on purpose.
- Context comes from the real desktop: focused window (hyprctl), media players (MPRIS via busctl), the music server's `now_playing`.
- Follow-ups: "start a timer" → "For how long?" → "ten minutes". "Do you mean the music or the video?" → "the video".
  "never mind" cancels. Closing windows, locking, Wi-Fi and clearing the queue ask "Sure?" first; any other answer
  ("the wifi") is read as a correction.
- Pipe speech-to-text into stdin (one utterance per line); use `--json` for machine-readable output.

On 12 scripted conversations (`bench/followups.py`, dry run) qwen2.5:7b and llama3.1:8b completed 11 and gemma4:e2b 9. The one
failure they shared was a bug that has since been fixed.

## Voice

```sh
uv venv -p 3.12 .venv-voice && uv pip install -p .venv-voice/bin/python faster-whisper piper-tts
mkdir -p ~/.local/share/intentgate/voices
.venv-voice/bin/python -m piper.download_voices --data-dir ~/.local/share/intentgate/voices en_US-lessac-medium
.venv-voice/bin/python -m examples.demo.voice              # press Enter, hear a beep, speak
.venv-voice/bin/python -m examples.demo.voice --signal     # or bind a key to: pkill -USR1 -f demo.voice
```

Mic via `pw-record` (stops after 0.8 s of silence), faster-whisper `base.en` on the CPU (~1 s per sentence, leaves the
GPU to the LLM), Piper for speech. After a question ("For how long?") it listens again on its own. `--wav` runs on
WAV files instead of the mic (used for testing). Python 3.12 because the speech libraries have no 3.15 builds;
audio is passed to Whisper as raw samples because PyAV 19 breaks faster-whisper's file decoder.

## Speed

Warm turns take 0.3-1.1 s with qwen2.5:7b on an RTX 3050 with 6 GB; the first turn takes about 3 s while the model loads.
The demo uses a context size of 4096 so that a 7B model fits on that GPU. If turns take much longer, compare the GPU's current
and maximum memory clocks with `nvidia-smi -q -d CLOCK`: on a hot laptop the driver can hold them far below the maximum.
