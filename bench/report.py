"""Summarise results JSON: accuracy by expected kind, error types, latency."""
import collections
import json
import statistics
import sys

R = json.load(open(sys.argv[1]))
print(f"{'model|policy|split':28} {'total':>7} {'act':>7} {'ask':>7} {'chat':>7}  errors                           med_s")
for key, rows in R.items():
    def acc(kind):
        rs = [r for r in rows if r["expect"] == kind]
        return f"{sum(r['ok'] for r in rs)}/{len(rs)}"
    errs = collections.Counter(r["err"] for r in rows if r["err"])
    print(f"{key:28} {sum(r['ok'] for r in rows):>3}/{len(rows):<3} {acc('act'):>7} {acc('ask'):>7} {acc('chat'):>7}  "
          f"{dict(errs)!s:32} {statistics.median(r['lat'] for r in rows):.2f}")
if "-v" in sys.argv:
    print("\nAll 'ask' outcomes (check by eye) and failures:")
    for key, rows in R.items():
        for r in rows:
            if not r["ok"] or r["kind"] == "ask":
                print(f"  {key:26} {'ok ' if r['ok'] else 'BAD'} {r['utt'][:30]:30} want={r['expect']} "
                      f"got={r['kind']}:{r['tool']} {json.dumps(r['args'])[:40]} | {r['text'][:70]!r}")
