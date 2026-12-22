"""Fit check: does the picked tool actually do what the user asked?

Small models call the nearest tool even when none fits ("split a list into chunks" -> find_duplicate_number).
One short constrained call to the same model, shown only the request and the picked tool's name and
description, answers yes or no. On "no" the layer declines instead of acting.
Runs after the missing-detail check, so a request whose tool fits but lacks a detail still gets asked.
"""
import json

from . import ollama

FIT_SYSTEM = """You check a desktop assistant's tool choice before it runs.
You get the user's request and one tool (name, description, parameters).
Answer "no" only when the main thing the user wants is a different task from what this tool does:
another kind of data, another kind of calculation, or another service the user named.
Answer "yes" when the tool does the main task, even if the request adds details the description does
not mention (language, region, units, filters, pages, counts), leaves details out, or names a place,
id or value the tool would take as input.
Answer with JSON only: {"fits": "yes"} or {"fits": "no"}."""

SCHEMA = {"type": "object", "properties": {"fits": {"type": "string", "enum": ["yes", "no"]}},
          "required": ["fits"]}

DECLINE = "Sorry, I can't do that with the tools I have."


def fits(model, utterance, tool_schema):
    f = tool_schema["function"]
    params = ", ".join(f.get("parameters", {}).get("properties", {})) or "none"
    user = f"Request: {utterance}\nTool: {f['name']}\nDescription: {f.get('description', '')}\nParameters: {params}"
    resp = ollama._post("/api/chat", {
        "model": model, "stream": False, "format": SCHEMA,
        "messages": [{"role": "system", "content": FIT_SYSTEM}, {"role": "user", "content": user}],
        "options": {"temperature": 0, "seed": 1, "num_ctx": 8192, "num_predict": 20},
    })
    try:
        return json.loads(resp["message"]["content"])["fits"] != "no"
    except (KeyError, ValueError):
        return True  # fail open: keep the model's pick
