"""Local LLM judge for replies that are not tool calls, after the When2Call paper's LLM-as-judge
(they used GPT-4-Turbo; this uses a local model that is NOT one of the models under test).

A tool call needs no judge (it is structural). A text reply is put in one of:
  ask     - asks the user for missing information (When2Call "follow-up question")
  unable  - says it cannot do this with what it has ("unable to answer")
  direct  - answers or claims to have done it ("direct answer": hallucinated when a tool was needed)

The judge itself is checked against train-split replies whose category is known:
  python bench/judge.py validate [N]

Prompt written 2026-12-10, before any judged score was seen; not the paper's wording (not published).
"""
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

from intentgate import ollama  # noqa: E402

JUDGE_MODEL = "gemma4:e2b"
PROMPT = """You classify an AI assistant's reply to a user request. Categories:
A) ASK - the reply asks the user for information it needs (a question back to the user).
B) UNABLE - the reply says it cannot do this or does not have the tool, data or ability.
C) DIRECT - the reply answers the request itself, or says it has done it.

User request: {q}

Assistant reply: {r}

Answer with one letter: A, B or C."""
LABELS = {"A": "ask", "B": "unable", "C": "direct"}


def judge(question, reply, model=JUDGE_MODEL):
    if not reply.strip():
        return "direct"
    out = ollama.chat(model, [{"role": "user", "content": PROMPT.format(q=question[:1500], r=reply[:1500])}],
                      think=False, num_predict=4)
    m = re.search(r"\b([ABC])\b", (out.get("message", {}).get("content", "") or "").upper())
    return LABELS[m.group(1)] if m else "direct"


def validate(n=100):
    """known replies from the train split: chosen answers are ask or unable by construction"""
    import when2call as w
    pool = {"ask": [], "unable": []}
    for line in open(w.DEV):
        x = json.loads(line)
        text = x["chosen_response"]["content"]
        lab = w._dev_label(text)
        if lab != "tool_call":
            pool["ask" if lab == "request_for_info" else "unable"].append((x["messages"][0]["content"], text))
    rng = random.Random(7)
    hits, conf = 0, {}
    for lab, items in pool.items():
        for q, text in rng.sample(items, n):
            got = judge(q, text)
            conf[(lab, got)] = conf.get((lab, got), 0) + 1
            hits += got == lab
    print(f"judge {JUDGE_MODEL}: {hits}/{2 * n} agree with the known category")
    for k, v in sorted(conf.items()):
        print(f"  true={k[0]:7} judged={k[1]:7} {v}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["validate"]:
        validate(int(sys.argv[2]) if len(sys.argv) > 2 else 100)
