# Development notes

Early experiments on hand-written desktop cases, kept for the record. They predate the When2Call results in the
[README](../README.md). "Dev" cases were used for tuning; "test" cases were held out and scored once.

## Context rule

Layer v0 (gate + look-alike detection + context rule) was scored once on the held-out test split.

| model | naive | strong prompt | layer | paired-context cases (naive → layer) |
|---|---|---|---|---|
| qwen2.5:7b | 13/21 | 15/21 (3 needless questions) | 15/21 (0 needless questions) | 2/9 → 4/9 |
| llama3.1:8b | 15/21 | 14/21 | 18/21 | 4/9 → 7/9 |
| gemma4:e2b | 14/21 | 15/21 | 15/21 | 3/9 → 4/9 |

Every test change traces to the context rule (switch or ask) except one nondeterministic flip; no case got worse.
Caveats: tool scopes are hand-written for the benchmark tools; the test split shares the rule's design pattern with dev;
the "on a call" source has no test case. The test split is now spent: new features need new held-out cases.

## Shelved: re-asking on text replies

Re-asking the model when it replies in text (`retry_text`, `retry_questions`) is off by default.
On new dev cases it changed 1 of 26 results and that one became a wrong tool (`music_play_now` for "next one please").
The underlying failure is same-source look-alikes, not reluctance to call a tool. Not scored on test.

## Schema and source checks (`use_checks`)

After the model picks a tool, reject it if its arguments break the tool's schema
or it needs a source that isn't running (`music_seek` with no music app); then re-ask once without those tools.
Bad *optional* arguments are dropped instead. A meaning-rank check was tried and dropped: on dev it rejected
13 correct picks for 5 wrong ones.
- dev (52 cases × 3 models): +3 fixed, 0 broken.
- test (25 new held-out cases × 3 models): qwen 22→23, llama 23→22, gemma 21→22. The llama loss was a rejected
  optional `video_id`; the drop-instead rule was added *after* the test run, so that test is spent too.
- Re-pick costs about 1–3s extra when it fires (warm model).

## Missing details (`ask_for`)

Ask for a missing detail instead of guessing it. The integrator lists the fields a user
must say themselves (timer length, URL, search query, app name, workspace number; see `ASK_FOR` in `bench/tools.py`).
If the model fills one with a value that isn't in the user's words ("launch an app" → `app: "your_desired_app_name"`),
the layer asks the field's question ("Which app?"). Fields with safe defaults (weather location, calendar date) are not listed.
26 new frozen cases (`bench/cases4.py`), pairs of "missing" vs "given" plus defaultable controls.
- dev (65 cases × 3 models, new + all old dev): +11 fixed, 0 broken. One tweak after seeing dev: "google" added to the filler words.
- test (13 new held-out cases): qwen 11→13, llama 8→13, gemma 12→12. 0 broken. The strong prompt ("ask if missing
  something") gave no gain over naive for qwen or llama.
- Costs nothing extra: no model call, just a word check.
- Caveats: the field list is hand-written; the cases and the fix share one author; 13 test cases is small.
  gemma's problem is the opposite (asks when it shouldn't: "Where are you located?") and this fix doesn't touch it.
  A lucky pass on dev: "what's twelve times twelve" → model tried a shell command → layer asked "Which command?".
  The test split is now spent.

## Retry with defaults (`defaults_retry`)

When the model asks a question but nothing is vague, re-ask it to use sensible defaults
(must-say fields are still asked for); and when "it"/"that" points at nothing in context ("shut it off"), ask
"What do you mean by "it"?" instead of guessing. 22 new frozen cases (`bench/cases5.py`).
- dev (76 cases × 3 models): +12 fixed, 2 broken (llama "dim it" now asks; gemma's retry sent a recordings question to web search).
  "online" was added to the filler words after seeing dev.
- test (11 new held-out cases): qwen 10→10, llama 9→9, gemma 9→9. **No gain on test**: treat the dev gain as overfitting.
  It stays in the runtime because the vague-pronoun ask makes follow-ups ("the wifi") possible.

## Open problems

- gemma4:e2b asks too often: "how cold is it outside" gets "What location?".
- Wrong picks between tools of one app: "play more like this" calls `music_play_now` instead of `music_start_radio`.
