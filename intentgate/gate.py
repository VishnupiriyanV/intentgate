"""Step 1 of the layer: is this utterance a command or just chat?

One short LLM call with no tools and a fixed system prompt (so Ollama can cache the prefix).
Output is constrained to {"route": "command" | "chat"}.
"""
import json

from . import ollama

GATE_SYSTEM = """You sort what a user says to their desktop voice assistant into one of two routes.

command: the user wants something done on the computer, or needs live or personal information
  (media, volume, windows, apps, files, settings, timers, weather, calendar, news, web lookups,
  their own recordings), including vague or incomplete requests like "pause" or "open it".
chat: greetings, thanks, apologies, filler, reactions, jokes, opinions, small talk, and questions
  answerable from general knowledge or arithmetic without looking anything up.

Examples:
"cheers mate" -> chat
"ok cool" -> chat
"why is the sky blue" -> chat
"what's 7 plus 9" -> chat
"wait, hold on" -> chat
"bump the volume up" -> command
"is it going to rain later" -> command
"stop that" -> command
"show me my downloads folder" -> command
"what's the latest on the election" -> command

Answer with JSON only: {"route": "command"} or {"route": "chat"}."""

SCHEMA = {"type": "object", "properties": {"route": {"type": "string", "enum": ["command", "chat"]}},
          "required": ["route"]}


def route(model, utterance):
    resp = ollama._post("/api/chat", {
        "model": model, "stream": False, "format": SCHEMA,
        "messages": [{"role": "system", "content": GATE_SYSTEM}, {"role": "user", "content": utterance}],
        "options": {"temperature": 0, "seed": 1, "num_ctx": 8192, "num_predict": 20},
    })
    try:
        return json.loads(resp["message"]["content"])["route"]
    except (KeyError, ValueError):
        return "command"  # fail open: let the tool-calling step decide
