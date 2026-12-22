"""The decision layer. Returns a Decision dict:
  {"kind": "act", "tool": name, "args": {...}, "via": ...}
  {"kind": "chat", "text": reply}
  {"kind": "ask", "text": question}
"""
from . import checks, confusables, egate, fit, missing, ollama, resolve
from .tools import normalize_all

# Same prompt as the naive baseline, so the layer's steps are the only difference measured.
ACT_SYSTEM = ("You are a voice assistant running on the user's Linux desktop. "
              "If the request needs an action or live information, call exactly one tool. "
              "If it is conversation or something you already know, answer briefly in plain text without calling a tool.")
CHAT_SYSTEM = "You are a friendly voice assistant. Reply in one short spoken sentence."
RETRY_SYSTEM = ("The user just spoke a command to their Linux desktop assistant. Carry it out by calling "
                "the single most fitting tool, using sensible defaults for anything they did not say. "
                "Only if it is plain conversation or general knowledge with nothing to do on the computer, "
                "reply with exactly: NO_TOOL")


class Layer:
    def __init__(self, tools, scopes=None, namespace=confusables.default_namespace,
                 threshold=0.75, use_gate=True, use_resolve=True, retry_text=False, retry_questions=False,
                 requires=None, use_checks=False, ask_for=None,
                 defaults_retry=False, tool_aware_gate=False, fit_check=False):
        tools = normalize_all(tools)
        self.tools = tools
        self.by_name = {t["function"]["name"]: t for t in tools}
        self.scopes = scopes or {}
        self.use_gate, self.use_resolve = use_gate, use_resolve
        self.retry_text, self.retry_questions = retry_text, retry_questions
        self.requires, self.use_checks = requires or {}, use_checks
        self.ask_for = ask_for or {}
        self.defaults_retry = defaults_retry
        self.tool_aware_gate = tool_aware_gate
        self.fit_check = fit_check
        self.neighbors = confusables.neighbors(confusables.pairs(tools, threshold, namespace=namespace)) if use_resolve else {}

    @classmethod
    def recommended(cls, tools, fit_check=False, **overrides):
        """The settings the benchmarks call layer_tg (layer_fit with fit_check=True): checks on, must-say
        fields derived from the schemas, defaults retry, tool-aware chat gate. Tools in any common format."""
        tools = normalize_all(tools)
        kw = dict(use_checks=True, ask_for=missing.derive_ask_for(tools), defaults_retry=True,
                  tool_aware_gate=True, fit_check=fit_check)
        kw.update(overrides)
        return cls(tools, **kw)

    def decide(self, model, utterance, ctx=None):
        ctx = ctx or {}
        if self.use_gate and egate.route(utterance, tools=self.tools if self.tool_aware_gate else None) == "chat":
            r = ollama.chat(model, [{"role": "system", "content": CHAT_SYSTEM},
                                    {"role": "user", "content": utterance}], num_predict=60)
            return {"kind": "chat", "text": r["message"].get("content", ""), "via": "gate"}
        r = ollama.chat(model, [{"role": "system", "content": ACT_SYSTEM},
                                {"role": "user", "content": utterance}], self.tools)
        name, args = ollama.first_tool_call(r)
        text = r.get("message", {}).get("content", "") or ""
        if not name:
            kind = "ask" if "?" in text else "chat"
            # fix 4: the model asked, but nothing is vague -> retry with defaults; fix 2 still asks for must-say fields
            over_ask = kind == "ask" and self.defaults_retry and not missing.vague_referent(utterance, ctx)
            if (kind == "chat" and self.retry_text) or (kind == "ask" and self.retry_questions) or over_ask:
                r2 = ollama.chat(model, [{"role": "system", "content": RETRY_SYSTEM},
                                         {"role": "user", "content": utterance}], self.tools)
                name, args = ollama.first_tool_call(r2)
            if not name:
                return {"kind": kind, "text": text, "via": "model (after retry)" if over_ask else "model"}
        if self.defaults_retry:  # fix 4, other half: "shut it off" with nothing running -> don't guess
            vague = missing.vague_referent(utterance, ctx)
            if vague:
                return {"kind": "ask", "text": f'What do you mean by "{vague}"?', "via": "vague referent",
                        "pronoun": vague}
        if self.ask_for:  # fix 2: a must-say field the user never said -> ask for it
            q = missing.missing_question(self.by_name[name], args, utterance, self.ask_for)
            if q:
                return {"kind": "ask", "text": q, "via": f"missing detail for {name}"}
        if self.use_checks:
            args = checks.clean_args(self.by_name[name], args)
            problem = (checks.schema_problem(self.by_name[name], args)
                       or checks.absent_problem(name, ctx, self.requires))
            if problem:
                # drop the rejected tool and every tool whose source isn't running, then re-ask once
                keep = [t for t in self.tools if t["function"]["name"] != name
                        and not checks.absent_problem(t["function"]["name"], ctx, self.requires)]
                r = ollama.chat(model, [{"role": "system", "content": ACT_SYSTEM},
                                        {"role": "user", "content": utterance}], keep)
                name, args = ollama.first_tool_call(r)
                if not name:
                    text = r.get("message", {}).get("content", "") or ""
                    return {"kind": "ask" if "?" in text else "chat", "text": text, "via": problem}
                args = checks.clean_args(self.by_name[name], args)
        if self.use_resolve and name in self.neighbors:
            candidates = [name] + self.neighbors[name]  # the pick first, then look-alikes by similarity
            verdict, value = resolve.resolve(name, ctx, candidates, self.scopes)
            if verdict == "ask":
                return {"kind": "ask", "text": value,
                        "options": resolve.options(name, ctx, candidates, self.scopes)}
            if verdict == "switch":
                args = resolve.refill_args(model, utterance, self.by_name[value], ACT_SYSTEM)
                return self._act(model, utterance, value, args, f"switched from {name}")
        return self._act(model, utterance, name, args, "")

    def _act(self, model, utterance, name, args, via):
        # fix 5 (opt-in): the picked tool does a different task -> decline instead of calling it
        if self.fit_check and not fit.fits(model, utterance, self.by_name[name]):
            return {"kind": "chat", "text": fit.DECLINE, "via": f"fit check rejected {name}"}
        d = {"kind": "act", "tool": name, "args": args}
        if via:
            d["via"] = via
        return d
