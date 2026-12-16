"""Baseline: IBM ALTK's SPARC pre-tool check on top of the naive tool pick.

Needs the separate environment (.venv-sparc, agent-lifecycle-toolkit). Run through bench/run.py with that Python:
    .venv-sparc/bin/python bench/run.py qwen2.5:7b sparc every results/sparc.json

The model picks a tool with the naive prompt (same as `naive`). SPARC then checks the call, judged by the same
local model, with the desktop state written into the conversation. A reject is scored as "ask the user"
(SPARC itself never asks; a host would have to). SPARC errors let the call through and are counted.

Only SPARC's hallucination check is used: its function-selection check ("fast_track") failed JSON-schema
validation on 3 of 4 trial calls with qwen2.5:7b as judge, so it can't run reliably on local 7B models.
"""
import json

from intentgate import ollama
from intentgate.context import describe

_COMP = {}
STATS = {"checked": 0, "rejected": 0, "error": 0}


def _component(model):
    if model not in _COMP:
        from altk.core.llm import get_llm
        from altk.core.toolkit import ComponentConfig
        from altk.pre_tool.core import SPARCReflectionConfig
        from altk.pre_tool.core.consts import METRIC_GENERAL_HALLUCINATION_CHECK
        from altk.pre_tool.sparc import SPARCReflectionComponent
        import litellm
        if not getattr(litellm, "_ig_ctx", False):  # same context as the tool pick, or Ollama reloads the model per call
            for fn in ("completion", "acompletion"):
                orig = getattr(litellm, fn)
                setattr(litellm, fn, lambda *a, _o=orig, **k: _o(*a, **{"num_ctx": ollama.DEFAULT_CTX, **k}))
            litellm._ig_ctx = True
        llm = get_llm("litellm.ollama.output_val")(model_name=model)
        cfg = SPARCReflectionConfig(general_metrics=[METRIC_GENERAL_HALLUCINATION_CHECK],
                                    function_metrics=None, parameter_metrics=None)
        _COMP[model] = SPARCReflectionComponent(config=ComponentConfig(llm_client=llm), custom_config=cfg)
    return _COMP[model]


def sparc(model, utt, ctx, tools, base_system):
    from altk.core.toolkit import AgentPhase
    from altk.pre_tool.core import SPARCReflectionRunInput
    r = ollama.chat(model, [{"role": "system", "content": base_system}, {"role": "user", "content": utt}], tools)
    name, args = ollama.first_tool_call(r)
    if not name:
        return r
    msgs = [{"role": "system", "content": base_system + "\nCurrent desktop state: " + describe(ctx)},
            {"role": "user", "content": utt}]
    call = {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    out = _component(model).process(SPARCReflectionRunInput(messages=msgs, tool_specs=tools, tool_calls=[call]),
                                     phase=AgentPhase.RUNTIME)
    res = out.output.reflection_result
    STATS["checked"] += 1
    decision = getattr(res.decision, "value", res.decision)
    if decision == "reject":
        STATS["rejected"] += 1
        why = "; ".join(i.explanation for i in res.issues)[:300]
        return {"decision": {"kind": "ask", "text": "Could you clarify? (" + why + ")", "via": "sparc reject"}}
    if decision == "error":
        STATS["error"] += 1
    return {"decision": {"kind": "act", "tool": name, "args": args, "via": f"sparc {decision}"}}
