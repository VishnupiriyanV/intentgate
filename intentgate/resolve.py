"""Step 3 of the layer: settle look-alike tools from desktop context, or ask.

Each tool may declare a scope: the context sources it acts on.
  {"music"}                  - only the music app
  {"music", "browser_video"} - any media player (MPRIS)
  {"*"}                      - everything (system volume)
  (absent)                   - not tied to context; the model's choice stands

For every active source, find the tool in the confusable group that handles it:
an exact-scope tool first, then the model's own pick if it covers the source, then any tool
that covers it. One handler -> use it. Several -> ask which one. None active -> keep the pick.
"""
from . import ollama

SOURCES = {"music": "the music", "browser_video": "the video", "on_call": "the call"}


def active_sources(ctx):
    return [s for s in SOURCES if ctx.get(s) in ("playing", True)]


def _covers(scope, src):
    return scope is not None and ("*" in scope or src in scope)


def handler(src, chosen, group, scopes):
    """group is ordered: the model's pick first, then look-alikes by similarity."""
    if scopes.get(chosen) == {src}:
        return chosen
    exact = [t for t in group if scopes.get(t) == {src}]
    if exact:
        return exact[0]
    if _covers(scopes.get(chosen), src):
        return chosen
    covering = [t for t in group if _covers(scopes.get(t), src) and "*" not in scopes[t]]
    covering += [t for t in group if _covers(scopes.get(t), src) and "*" in scopes[t]]
    return covering[0] if covering else None


def resolve(chosen, ctx, group, scopes):
    """Return ("keep", chosen) | ("switch", tool) | ("ask", question)."""
    if not group or not any(scopes.get(t) for t in group):
        return "keep", chosen
    active = active_sources(ctx)
    handlers = {}
    for src in active:
        h = handler(src, chosen, group, scopes)
        if h:
            handlers.setdefault(h, []).append(src)
    if not handlers:
        return "keep", chosen
    if len(handlers) == 1:
        tool = next(iter(handlers))
        return ("keep" if tool == chosen else "switch"), tool
    labels = [SOURCES[s] for srcs in handlers.values() for s in srcs]
    return "ask", "Do you mean " + " or ".join(labels) + "?"


def refill_args(model, utterance, tool_schema, system):
    """Re-ask the model with only the target tool so its arguments fit that tool."""
    r = ollama.chat(model, [{"role": "system", "content": system},
                            {"role": "user", "content": utterance}], [tool_schema])
    name, args = ollama.first_tool_call(r)
    return args if name == tool_schema["function"]["name"] else {}
