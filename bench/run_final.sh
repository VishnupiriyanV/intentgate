#!/bin/bash
# Final set: fresh (150, unseen) then holdout (150) then test (300), qwen and llama, naive / layer_tg / sparc, then judged scores.
# Saves after every case; rerunning resumes where it stopped.
cd "$(dirname "$0")/.."
PY=.venv-sparc/bin/python
log() { echo "$(date +%H:%M) $*" >> results/final_progress.txt; }
for split in fresh holdout test; do
  for m in qwen2.5:7b llama3.1:8b; do
    log "start $split $m"
    $PY bench/when2call.py $m naive,layer_tg,sparc results/final_$split.json $([ $split != test ] && echo $split) \
      >> results/final_$split.log 2>&1 || { log "STOPPED $split $m: $(tail -1 results/final_$split.log) - rerun bench/run_final.sh to resume"; exit 1; }
    log "done $split $m: $(grep "^== $m" results/final_$split.log | tail -3 | tr '\n' ' ')"
  done
  python3 bench/score_judged.py results/final_$split.json $split > results/final_${split}_judged.txt 2>&1
  log "judged $split"
done
log "ALL DONE"
