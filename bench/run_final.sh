#!/bin/bash
# Final set: fresh (150, unseen; naive / layer_tg / sparc) then holdout (150; naive / layer_tg).
# The test split is spent and was scored in the first run, so it is skipped.
# MODELS picks which models this machine runs (default both), e.g. MODELS=qwen2.5:7b on one, llama3.1:8b on another.
# SPARC_MODELS limits the SPARC baseline to some models, e.g. SPARC_MODELS=qwen2.5:7b.
# Saves after every case; rerunning resumes where it stopped.
cd "$(dirname "$0")/.."
PY=${PY:-.venv-sparc/bin/python}
MODELS=${MODELS:-"qwen2.5:7b llama3.1:8b"}
SPARC_MODELS=${SPARC_MODELS-$MODELS}  # models that also get the SPARC baseline on fresh
log() { echo "$(date +%H:%M) $*" >> results/final_progress.txt; }
for split in fresh holdout; do
  for m in $MODELS; do
    pol=naive,layer_tg
    [ $split = fresh ] && [[ " $SPARC_MODELS " == *" $m "* ]] && pol=$pol,sparc
    log "start $split $m"
    $PY bench/when2call.py $m $pol results/final_$split.json $split \
      >> results/final_$split.log 2>&1 || { log "STOPPED $split $m: $(tail -1 results/final_$split.log) - rerun bench/run_final.sh to resume"; exit 1; }
    log "done $split $m: $(grep "^== $m" results/final_$split.log | tail -3 | tr '\n' ' ')"
  done
done
log "ALL DONE ($MODELS)"
