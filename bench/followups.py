"""End-to-end evaluation of the runtime (intentgate.assistant) on multi-turn conversations.
Frozen 2026-12-06 before the first run. Uses the real tool set: built-ins + configured MCP servers.
Dry run only: nothing is executed. Each conversation passes when its LAST turn matches `want`.

usage: python3 bench/followups.py MODEL[,MODEL] [OUT.json]
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

from cases import PLAY_BOTH, FIREFOX, eq, has, num  # noqa: E402
from run import check_arg  # noqa: E402
from examples.demo.assistant import DEFAULT_CONFIG, Assistant  # noqa: E402

NONE = ("none", None, None)  # nothing acted on: chat or cancelled

CONVOS = [
    ("timer", ["start a timer", "ten minutes"], {}, ("act", "set_timer", ("minutes", num(10)))),
    ("site", ["open a website", "github.com"], {}, ("act", "open_url", ("url", has("github")))),
    ("app", ["launch an app", "firefox"], {}, ("act", "launch_app", ("app", has("firefox")))),
    ("ws", ["switch to a different workspace", "four"], FIREFOX, ("act", "switch_workspace", ("number", num(4)))),
    ("note", ["send me a notification", "stand up"], {}, ("act", "send_notification", ("message", has("stand")))),
    ("pausevid", ["pause", "the video"], PLAY_BOTH, ("act", "media_player_control", ("action", eq("pause")))),
    ("downmusic", ["turn it down", "the music"], PLAY_BOTH, ("act", "music_set_volume", None)),
    ("cancel", ["set a countdown", "never mind"], {}, NONE),
    ("file", ["find a file", "my tax return"], {}, ("act", "file_search", ("query", has("tax")))),
    ("confirm", ["close this window", "yes"], FIREFOX, ("act", "close_window", None)),
    ("wifi", ["shut it off", "the wifi"], {}, ("act", "toggle_wifi", ("enabled", eq(False)))),
    ("recs", ["search my recordings", "the lecture on entropy"], {}, ("act", "recordings_search", ("query", has("entropy")))),
]


def judge(want, d):
    kind, tool, chk = want
    if kind == "none":
        return d["kind"] != "act"
    if d["kind"] != "act" or d.get("tool") != tool:
        return False
    return not chk or check_arg(d.get("args", {}), chk)


def main():
    models = sys.argv[1].split(",")
    out = sys.argv[2] if len(sys.argv) > 2 else None
    results = {}
    for m in models:
        bot = Assistant(dict(DEFAULT_CONFIG, model=m), log=lambda *a: None)
        bot.warm()
        rows = []
        for name, turns, ctx, want in CONVOS:
            bot.pending = None
            said, lat = [], []
            for t in turns:
                t0 = time.time()
                r = bot.handle(t, execute=False, ctx=ctx)
                lat.append(round(time.time() - t0, 2))
                said.append(r["say"])
            ok = judge(want, r["decision"])
            rows.append(dict(name=name, turns=turns, said=said, lat=lat, ok=ok,
                             final={k: r["decision"].get(k) for k in ("kind", "tool", "args")}))
            print(f"{m:12} {'OK ' if ok else 'BAD'} {name:10} {' | '.join(said)[:110]}  {lat}", flush=True)
        bot.close()
        results[m] = rows
        print(f"{m}: {sum(r['ok'] for r in rows)}/{len(rows)}", flush=True)
    if out:
        json.dump(results, open(out, "w"), indent=1)


if __name__ == "__main__":
    main()
