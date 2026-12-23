"""The decision layer. Returns a Decision dict:
  {"kind": "act", "tool": name, "args": {...}, "via": ...}
  {"kind": "chat", "text": reply}
  {"kind": "ask", "text": question, ...}   pass it with the user's reply to Layer.answer() to continue
An ask about a missing detail also carries "tool", "args" (what is known so far) and "missing" (field names).
"""
import datetime
import re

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
                 defaults_retry=False, tool_aware_gate=False, fit_check=False, system=None, today=None):
        """system: replaces the default "voice assistant on a Linux desktop" prompt.
        today: True (the real date) or a datetime.date; tells the model the date so "tomorrow" can be filled in."""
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
        self.system, self.today = system or ACT_SYSTEM, today
        self.neighbors = confusables.neighbors(confusables.pairs(tools, threshold, namespace=namespace)) if use_resolve else {}

    @classmethod
    def recommended(cls, tools, fit_check=False, never_ask=(), **overrides):
        """The settings to start with: checks on, must-say fields derived from the schemas, defaults retry,
        tool-aware chat gate, today's date in the prompt. The benchmarks call this layer_rec; layer_tg is the
        same without the date. Tools in any common format.
        never_ask: field names the user should not be bothered with ({"lang", "page"}); the model's value is used."""
        tools = normalize_all(tools)
        ask_for = {t: {f: q for f, q in fields.items() if f not in never_ask}
                   for t, fields in missing.derive_ask_for(tools).items()}
        kw = dict(use_checks=True, ask_for=ask_for, defaults_retry=True,
                  tool_aware_gate=True, fit_check=fit_check, today=True)
        kw.update(overrides)
        return cls(tools, **kw)

    def decide(self, model, utterance, ctx=None, history=None):
        """history: earlier turns as Ollama chat messages, oldest first. Details the user gave there count as said.
        Include the tool calls and their results, not only the text: without them qwen2.5 copies the pattern and
        makes the next answer up ("and in Berlin?" -> "Cloudy, 10 degrees") instead of calling the tool:
          {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": ..., "arguments": {...}}}]},
          {"role": "tool", "content": "Sunny, 12 degrees."}"""
        ctx, history = ctx or {}, list(history or [])
        d = self._decide(model, utterance, ctx, history)
        if d["kind"] == "ask":
            d["utterance"] = utterance
            if history:
                d["history"] = history
        return d

    def answer(self, model, decision, reply, ctx=None):
        """Continue after an "ask": decision is what decide() returned, reply is what the user said back.
        Returns a new decision, which can be another "ask" if more is missing. A caller that wants
        "never mind" or a change of subject handled should check for that first."""
        ctx, history = ctx or {}, decision.get("history", [])
        utterance, reply = decision["utterance"], reply.strip()
        both = f"{utterance}, {reply}"
        d = None
        if decision.get("missing"):  # the tool is settled: fill it in, keep the details already given
            name, asked = decision["tool"], decision["missing"][0]
            args = resolve.refill_args(model, both, self.by_name[name], self._system(), history)
            args = {**decision["args"], **{k: v for k, v in args.items() if v not in ("", None, [])}}
            # the reply was given for this field, so don't ask it again because of its wording ("google")
            d = self._finish(model, both, name, args, ctx, history, f"answer: {asked}", trusted={asked})
        elif decision.get("options"):  # "the music or the video?"
            words = set(re.findall(r"\w+", reply.lower()))
            for src, tool in decision["options"].items():
                if words & set(re.findall(r"\w+", resolve.SOURCES.get(src, src).lower())) - {"the"}:
                    args = resolve.refill_args(model, utterance, self.by_name[tool], self._system(), history)
                    d = self._finish(model, utterance, tool, args, ctx, history, f"answer: {src}")
                    break
        elif decision.get("pronoun"):  # "shut it off" + "the wifi" -> "shut the wifi off"
            both = re.sub(rf"\b{decision['pronoun']}\b", lambda _: reply.rstrip(".?!"), utterance, count=1, flags=re.I)
        if d is None:
            return self.decide(model, both, ctx, history)
        if d["kind"] == "ask":
            d["utterance"] = both
            if history:
                d["history"] = history
        return d

    def _system(self, base=None):
        base = base or self.system
        if not self.today:
            return base
        day = datetime.date.today() if self.today is True else self.today
        return f"{base} Today is {day:%A}, {day.isoformat()}."

    def _pick(self, model, utterance, history, tools, system=None):
        """(tool name or None, args, reply text). A tool name that does not exist counts as no pick."""
        r = ollama.chat(model, [{"role": "system", "content": system or self._system()}, *history,
                                {"role": "user", "content": utterance}], tools)
        name, args = ollama.first_tool_call(r)
        text = r.get("message", {}).get("content", "") or ""
        if name and name not in self.by_name:
            return None, {}, text or fit.DECLINE
        return name, args, text

    def _decide(self, model, utterance, ctx, history):
        # the gate reads one line on its own, so it cannot judge a follow-up: "and in Berlin?" looked like chat,
        # and the chat reply made the weather up. With history the tool step decides; it can still reply in text.
        if self.use_gate and not history and egate.route(utterance, tools=self.tools if self.tool_aware_gate else None) == "chat":
            r = ollama.chat(model, [{"role": "system", "content": CHAT_SYSTEM}, *history,
                                    {"role": "user", "content": utterance}], num_predict=60)
            return {"kind": "chat", "text": r["message"].get("content", ""), "via": "gate"}
        name, args, text = self._pick(model, utterance, history, self.tools)
        vague = None if history else missing.vague_referent(utterance, ctx)  # earlier turns can say what "it" is
        if not name:
            kind = "ask" if "?" in text else "chat"
            # fix 4: the model asked, but nothing is vague -> retry with defaults; fix 2 still asks for must-say fields
            over_ask = kind == "ask" and self.defaults_retry and not vague
            if (kind == "chat" and self.retry_text) or (kind == "ask" and self.retry_questions) or over_ask:
                name, args, _ = self._pick(model, utterance, history, self.tools,
                                           self._system(RETRY_SYSTEM))
            if not name:
                return {"kind": kind, "text": text, "via": "model (after retry)" if over_ask else "model"}
        if self.defaults_retry and vague:  # fix 4, other half: "shut it off" with nothing running -> don't guess
            return {"kind": "ask", "text": f'What do you mean by "{vague}"?', "via": "vague referent",
                    "pronoun": vague}
        return self._finish(model, utterance, name, args, ctx, history)

    def _finish(self, model, utterance, name, args, ctx, history, via="", trusted=()):
        """From a picked tool to a decision. Every path to an "act" goes through here."""
        ask = self._missing(name, args, utterance, history, trusted)
        if ask:
            return ask
        if self.use_checks:
            args = checks.clean_args(self.by_name[name], args)
            problem = (checks.schema_problem(self.by_name[name], args)
                       or checks.absent_problem(name, ctx, self.requires))
            if problem:
                # drop the rejected tool and every tool whose source isn't running, then re-ask once
                keep = [t for t in self.tools if t["function"]["name"] != name
                        and not checks.absent_problem(t["function"]["name"], ctx, self.requires)]
                name, args, text = self._pick(model, utterance, history, keep)
                if not name:
                    return {"kind": "ask" if "?" in text else "chat", "text": text, "via": problem}
                ask = self._missing(name, args, utterance, history)
                if ask:
                    return ask
                args = checks.clean_args(self.by_name[name], args)
                again = (checks.schema_problem(self.by_name[name], args)
                         or checks.absent_problem(name, ctx, self.requires))
                if again:
                    return {"kind": "chat", "text": fit.DECLINE, "via": again}
        if self.use_resolve and name in self.neighbors:
            candidates = [name] + self.neighbors[name]  # the pick first, then look-alikes by similarity
            verdict, value = resolve.resolve(name, ctx, candidates, self.scopes)
            if verdict == "ask":
                return {"kind": "ask", "text": value,
                        "options": resolve.options(name, ctx, candidates, self.scopes)}
            if verdict == "switch":
                new = resolve.refill_args(model, utterance, self.by_name[value], self._system(), history)
                shared = self.by_name[value]["function"]["parameters"]["properties"]
                new = {**{k: v for k, v in args.items() if k in shared}, **new}  # keep what is already known
                if self.use_checks:
                    new = checks.clean_args(self.by_name[value], new)
                ask = self._missing(value, new, utterance, history)
                if ask:
                    return ask
                if not checks.schema_problem(self.by_name[value], new):
                    name, args, via = value, new, f"switched from {name}"
                # else: the look-alike could not be filled in; the original pick is complete, so keep it
        # fix 5 (opt-in): the picked tool does a different task -> decline instead of calling it
        if self.fit_check and not fit.fits(model, utterance, self.by_name[name]):
            return {"kind": "chat", "text": fit.DECLINE, "via": f"fit check rejected {name}"}
        d = {"kind": "act", "tool": name, "args": args}
        if via:
            d["via"] = via
        return d

    def _missing(self, name, args, utterance, history, trusted=()):
        """fix 2: an "ask" decision when a must-say field was never said, else None"""
        if not self.ask_for:
            return None
        said = " ".join([m["content"] for m in history if m.get("role") == "user"] + [utterance])
        if self.use_checks:
            args = checks.clean_args(self.by_name[name], args)
        fields = [f for f in missing.missing_fields(self.by_name[name], args, said, self.ask_for, self.today)
                  if f not in trusted or args.get(f) in ("", None, [])]
        if not fields:
            return None
        return {"kind": "ask", "text": self.ask_for[name][fields[0]], "via": f"missing detail for {name}",
                "tool": name, "args": {k: v for k, v in args.items() if k not in fields}, "missing": fields}
