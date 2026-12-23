# intentgate

[![tests](https://github.com/VishnupiriyanV/intentgate/actions/workflows/tests.yml/badge.svg)](https://github.com/VishnupiriyanV/intentgate/actions/workflows/tests.yml)

A decision layer for local tool-calling models. Before a tool call runs, intentgate decides whether to act on it, reply in
text, or ask the user for a missing detail.

Small models tend to fill in details nobody gave them. With qwen2.5:7b and the request "start a timer":

| | result |
|---|---|
| Model alone | `set_timer(minutes=5)`, a value the user never said |
| With intentgate | asks "What minutes should I use?", then "ten" gives `set_timer(minutes=10)` |

![The same request in Open WebUI. Plain Ollama starts a 10-minute timer nobody asked for. Through intentgate-proxy the model asks for the length first.](https://raw.githubusercontent.com/VishnupiriyanV/intentgate/main/docs/demo.gif)

*Open WebUI with llama3.1:8b, first without and then with intentgate. Real screenshots, waiting time cut.*

It works with tool-calling [Ollama](https://ollama.com) models, needs no training, and has no Python dependencies.

[Install](#install) · [Usage](#usage) · [Reference](#reference) · [How it works](#how-it-works) · [Results](#results) · [Limits](#limits)

## Features

- **Asks for missing details** instead of letting the model invent them, and continues from the user's answer.
- **Resolves look-alike tools**, such as music volume and system volume, from what is currently running.
- **Validates calls** against the tool's schema before your code runs them.
- **Drops in without code** through an Ollama- and OpenAI-compatible proxy.

## Install

Requires Python 3.9 or later and a running Ollama.

```sh
git clone https://github.com/VishnupiriyanV/intentgate && cd intentgate
pip install -e .
ollama pull qwen2.5:7b && ollama pull nomic-embed-text
intentgate --tools examples/quickstart/tools.json "start a timer"
```

`nomic-embed-text` is a small embedding model the layer uses to tell small talk from requests and to find look-alike tools.

## Usage

### As a proxy, without code

```sh
intentgate-proxy                 # http://127.0.0.1:11435 -> your Ollama
```

In your app, change the Ollama URL from port 11434 to 11435. For OpenAI-style apps use `http://127.0.0.1:11435/v1`.

- Chats with tools are decided by intentgate. Everything else goes to Ollama, and so does the original request if the layer fails.
- Small talk is sent on without its tools, so the model cannot call one by mistake.
- Decided replies arrive in one piece, not word by word. The proxy adds about 0.1 s per warm request.
- Options: `--port`, `--ollama URL`, `--fit-check`, `--never-ask lang,page`.
- It listens on this computer only. `--listen 0.0.0.0` opens it to the network **without a password**.
- Tested with Open WebUI 0.14.3 (below) and with direct requests in both API formats.

#### Open WebUI

1. Start `intentgate-proxy`.
2. In Admin Settings, under Connections, set the Ollama URL to `http://127.0.0.1:11435`. If Open WebUI runs in Docker, start
   it with `--network host`, or `127.0.0.1` will mean the container.
3. In the model's settings, set function calling to **native** and turn off **built-in tools**. Open WebUI otherwise adds
   about 30 tools of its own (43,000 characters), more than fits in Ollama's default 4,096-token context. In our test
   llama3.1:8b then failed to call any tool correctly.
4. In the chat, choose your tools from the **+** menu.

### In Python

```python
from intentgate import Layer

MODEL = "qwen2.5:7b"
layer = Layer.recommended(tools)          # OpenAI, Ollama, Anthropic or MCP tool definitions

d = layer.decide(MODEL, "start a timer")
while d["kind"] == "ask":
    d = layer.answer(MODEL, d, input(d["text"] + " "))

if d["kind"] == "act":
    run(d["tool"], d["args"])             # your code runs the tool
else:
    print(d["text"])
```

intentgate never runs a tool itself. A complete small example is in `examples/quickstart/run.py`.

### On the command line

```sh
intentgate --tools tools.json "what's the weather in Paris"
echo "start a timer" | intentgate --tools tools.json      # one request per line, one JSON decision per line
```

Options: `--model`, `--context JSON`, `--fit-check`, `--host URL`.

## Reference

### Decisions

`decide()` and `answer()` return a dict:

| `kind` | meaning | other keys |
|---|---|---|
| `act` | run this tool | `tool`, `args` |
| `ask` | ask the user this | `text`; for a missing detail also `tool`, `args` (known so far), `missing` (field names) |
| `chat` | a plain reply, or a decline | `text` |

`via`, when present, names the step that decided. It is meant for debugging.

### `Layer.recommended(tools, ...)`

| option | what it does |
|---|---|
| `never_ask={"lang", "page"}` | fields the user should not be asked about; the model's value is used |
| `ask_for={"set_timer": {"minutes": "For how long?"}}` | your own questions, for exactly the fields you list (replaces the automatic list) |
| `fit_check=True` | declines when the picked tool does a different task; one extra short model call |
| `system="..."` | replaces the default prompt, which describes a voice assistant on a Linux desktop |
| `today=None` | leaves today's date out of the prompt (by default it is included, so "tomorrow" works) |
| `scopes`, `requires` | which running apps a tool acts on, or needs; see below |

By default it asks about every required text or number field that has no `enum` and no `default`. Declaring real
defaults in your schemas therefore means fewer questions.

### `layer.decide(model, utterance, ctx=None, history=None)`

`history` is the earlier conversation as Ollama messages; details the user gave there count as said.
Include the tool calls and their results. With text only, qwen2.5 made up the answer to a follow-up:

```python
history = [{"role": "user", "content": "weather in Paris?"},
           {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_weather", "arguments": {"city": "Paris"}}}]},
           {"role": "tool", "content": "Sunny, 12 degrees"}]
layer.decide(MODEL, "and in Berlin?", history=history)
```

### `layer.answer(model, decision, reply, ctx=None)`

Continues after an `ask`, keeping the details already known. It takes every reply as an answer, so check for
"never mind" or a change of subject first.

### Look-alike tools

```python
layer = Layer.recommended(tools,
    scopes={"music_set_volume": {"music"}, "system_set_volume": {"*"}},   # what each tool acts on
    requires={"music_seek": {"music"}})                                    # only works with the music app open
layer.decide(MODEL, "turn it down to 20", {"music": "playing"})            # -> music_set_volume
```

Sources are `music`, `browser_video` (each `"playing"` or `"paused"`) and `on_call` (`True`). If two could be meant, it asks.

### Settings

- `OLLAMA_HOST`: where Ollama runs (default `http://localhost:11434`).
- `INTENTGATE_EMBED_MODEL`: embedding model (default `nomic-embed-text`).
- `intentgate.ollama.DEFAULT_CTX`: context size (default 8192). 4096 fits a 7B model on a 6 GB GPU.

## How it works

1. **Small talk?** An embedding comparison sends greetings and general questions to a plain reply. Skipped when there is history.
2. **The model picks a tool**, with the prompt it would get without intentgate, plus today's date.
3. **Was every required detail said?** Code, not a model, compares each value with the user's words. It understands other
   forms: "Japanese Yen" is JPY, "3km" is 3000, "weekly" is 1week. If a value was invented, the layer asks.
4. **Is the call valid?** If it breaks the schema or its app isn't running, the model picks once more without that tool.
5. **Look-alikes** are settled from context, or by asking.
6. **Fit check** (optional): one short yes/no model call.

Most requests need one model call. A retry, a re-pick, a switch or the fit check adds one each.

## Results

[When2Call](https://arxiv.org/abs/2504.18851) cases from its `train_pref` file, 150 per set (50 of each type), judged by a local
gemma4:e2b. Each set was scored once, before its failures were read. Score is judged 4-class macro F1, higher is better:

| set | model | no layer | intentgate | + fit check |
|---|---|---|---|---|
| seed 2 | qwen2.5:7b | 44.3 | 49.2 | |
| seed 2 | llama3.1:8b | 36.0 | 51.0 | |
| seed 3 | qwen2.5:7b | 43.4 | 46.5 | **49.2** |
| seed 3 | llama3.1:8b | 38.3 | 51.4 | **57.5** |
| seed 4 | qwen2.5:7b | 43.1 | **47.0** | 46.9 |
| seed 4 | llama3.1:8b | 35.5 | 46.9 | **51.9** |
| seed 5 (current code) | qwen2.5:7b | 50.0 | 51.7 | **52.8** |
| seed 5 (current code) | llama3.1:8b | 38.5 | 52.5 | **58.8** |

Right action, out of 50 each (tool call / ask / decline):

| set | model | no layer | intentgate | + fit check |
|---|---|---|---|---|
| seed 2 | qwen2.5:7b | 49 / 15 / 44 | 45 / 35 / 43 | |
| seed 2 | llama3.1:8b | 49 / 1 / 34 | 45 / 32 / 38 | |
| seed 3 | qwen2.5:7b | 50 / 12 / 42 | 42 / 33 / 43 | 40 / 33 / 49 |
| seed 3 | llama3.1:8b | 50 / 1 / 33 | 42 / 32 / 35 | 42 / 32 / 45 |
| seed 4 | qwen2.5:7b | 50 / 9 / 45 | 38 / 32 / 44 | 36 / 32 / 46 |
| seed 4 | llama3.1:8b | 49 / 0 / 33 | 40 / 29 / 37 | 40 / 29 / 43 |
| seed 5 (current code) | qwen2.5:7b | 49 / 15 / 43 | 46 / 38 / 41 | 41 / 37 / 48 |
| seed 5 (current code) | llama3.1:8b | 49 / 0 / 33 | 45 / 34 / 34 | 45 / 34 / 45 |

- **The gain** is mostly in asking: llama asks in 0-1 of 50 cases on its own, 29-34 with the layer.
- **The gain is smaller for qwen2.5**, which already asks sometimes: +1.7 on seed 5, against +14.0 for llama3.1.
- **The cost** is correct tool calls that turn into questions: 3-4 of 50 with the current code, up to 12 before.
- **The fit check** suits llama3.1: it adds 11 correct declines on seed 5 and loses no tool calls. With qwen2.5 it loses 5.
- Seed 5 is the only set run on the current code. Between seeds 4 and 5, false questions about details the user had given were fixed.
- One seed 5 case counts as wrong for the layer because its tool list has two tools with the same name, which `Layer` refuses.
- For comparison: IBM ALTK SPARC scored 46.4 on seed 2 with qwen. The When2Call paper reports 61.3 for GPT-4o and 66.1 for an
  8B model fine-tuned on this task, on its own test set. Those figures are not directly comparable, but fine-tuning on
  the task is the stronger option where it is possible.

## Limits

- The benchmark checks which tool was called, not its arguments. Expect real accuracy to be lower.
- The word check catches invented values, not wrong ones: "33.8° S" passed as 33 instead of -33 gets through.
- Word forms are English-centred (numbers, dates, currencies). Other languages work when the value appears as written.
- It sometimes asks about technical fields. Use `never_ask`, or give those fields a `default` in the schema.
- Tested with qwen2.5:7b and llama3.1:8b, and on early desktop cases with gemma4:e2b.

## Troubleshooting

| problem | fix |
|---|---|
| "cannot reach Ollama" | start it with `ollama serve`, or set `OLLAMA_HOST` |
| "Ollama error 404" | pull the model named in the message |
| replies are slow | check `ollama ps`: if part of the model runs on the CPU, use a smaller context size |
| it asks about technical fields | `never_ask={...}`, or add a `default` to the schema |

## Development

```sh
for t in tests/test_*.py; do python3 $t; done      # no Ollama needed
```

- `intentgate/`: the layer and the proxy. `examples/`: quickstart and a [demo desktop assistant](https://github.com/VishnupiriyanV/intentgate/blob/main/examples/demo/README.md) with voice. `bench/`: benchmarks. `results/`: saved runs.
- To rerun the benchmark, put When2Call's data files in `external/when2call/`, then
  `python bench/when2call.py qwen2.5:7b naive,layer_rec OUT.json fresh4` and `python bench/score_judged.py OUT.json fresh4`.
- Earlier experiments, including ideas that did not work, are in the [development notes](https://github.com/VishnupiriyanV/intentgate/blob/main/docs/development-notes.md).

## Related work

IBM's [ALTK SPARC](https://github.com/AgentToolkit/agent-lifecycle-toolkit) checks a tool call before it runs but
does not ask the user; Home Assistant uses area context; some agent frameworks have an "ask the user" tool.

## License

[MIT](https://github.com/VishnupiriyanV/intentgate/blob/main/LICENSE)
