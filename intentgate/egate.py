"""Embedding-based command/chat gate. Model-independent and ~20ms.

k-nearest-neighbour vote over hand-written exemplars. Exemplars that matched benchmark
utterances were removed (2026-12-06); keep it that way.
Biased toward "command": a chat line sent to the tool step usually just gets a text reply,
but a command sent to chat is silently dropped.
"""
import math

from . import ollama

CHAT = [
    "hi there", "hello", "hey", "good evening", "good night", "thank you", "thanks a lot",
    "cheers", "appreciate it", "ok cool", "nice", "awesome", "got it", "sounds good", "no worries",
    "forget it", "cancel that thought", "wait hold on", "um", "uh let me see",
    "sorry", "my bad", "how's it going", "what's up", "are you there", "who are you", "what's your name",
    "you're great", "that was dumb", "you suck haha", "tell me something funny", "make me laugh",
    "tell me a story", "why is the sky blue", "how many legs does a spider have",
    "who wrote hamlet", "what is photosynthesis", "explain gravity simply", "what's 7 plus 9",
    "what's 15 percent of 80", "how do you spell necessary", "what does ubiquitous mean",
    "what's the largest planet", "translate hello to spanish", "I'm bored", "I'm tired",
    "do you like music", "what do you think about cats",
]
COMMAND = [
    "bump the volume up", "volume down", "mute", "make it quieter", "unmute the sound",
    "stop that", "resume", "play", "next track", "go back a song", "previous", "play some jazz",
    "put on my workout playlist", "who sings this", "what's playing", "repeat this song", "shuffle my songs",
    "add this to my queue", "remove that from the queue", "thumbs down this song", "rewind thirty seconds",
    "switch to workspace 4", "send this window to workspace 1", "fullscreen this", "maximise the window",
    "close this tab", "quit spotify", "start vs code", "launch the terminal", "open the browser",
    "show me my downloads folder", "where's my tax document", "find the photo from last week",
    "is it going to rain later", "what's the temperature outside", "what's on my calendar today",
    "do I have any meetings friday", "set an alarm for 7", "timer for 20 minutes", "remind me to call mom",
    "how's my battery", "is my laptop charging", "turn on bluetooth", "disconnect from wifi",
    "dim the screen", "brighter", "take a screenshot", "lock it", "what's in my clipboard",
    "what's the latest on the election", "search the web for cheap flights", "google rust tutorials",
    "who won the game last night", "stock price of nvidia", "what did my teacher say about the exam",
    "find where the podcast talked about sleep", "what recordings do I have", "open youtube",
    "send me a notification in 5 minutes", "run the build script", "delete that file",
    "open it", "turn it up",
]

_EMB = None


def _norm(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _index():
    global _EMB
    if _EMB is None:
        vecs = ollama.embed(["classification: " + t for t in CHAT + COMMAND])
        _EMB = [(_norm(v), "chat" if i < len(CHAT) else "command") for i, v in enumerate(vecs)]
    return _EMB


_TOOL_EMB = {}


def _tool_vecs(tools):
    texts = ["classification: " + t["function"]["name"].replace("_", " ") + ": " + t["function"].get("description", "")
             for t in tools]
    new = [t for t in texts if t not in _TOOL_EMB]
    if new:
        for t, v in zip(new, ollama.embed(new)):
            _TOOL_EMB[t] = _norm(v)
    return [_TOOL_EMB[t] for t in texts]


def route(utterance, k=7, chat_votes_needed=6, tools=None):
    """tools: if given, a line the exemplars call chat still goes to the tool step when it is at least as
    close to one of these tools' descriptions as to the nearest chat exemplar ("send $100 to Mary" with a
    payment tool). The exemplars only know desktop phrasing; the integrator's tools know their own domain."""
    q = _norm(ollama.embed(["classification: " + utterance])[0])
    sims = sorted(((sum(a * b for a, b in zip(q, v)), lab) for v, lab in _index()), reverse=True)
    chat_votes = sum(1 for _, lab in sims[:k] if lab == "chat")
    if chat_votes < chat_votes_needed:
        return "command"
    if tools:
        best_chat = max(s for s, lab in sims if lab == "chat")
        if max((sum(a * b for a, b in zip(q, v)) for v in _tool_vecs(tools)), default=-1) >= best_chat:
            return "command"
    return "chat"
