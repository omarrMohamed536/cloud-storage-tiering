#!/bin/bash
# Same pipeline as the EC2 run, on any machine (for development and checking).
set -euo pipefail
cd "$(dirname "$0")"
PY=${PY:-python3}
$PY src/preprocess.py --input data/raw --output data/processed
(cd src && $PY train.py --train ../data/processed --model-dir ../models --output-dir ../results/local)
for POP in Pop1 Pop2; do
  (cd src && $PY apply_tiering.py --raw ../data/raw --model-dir ../models --pop $POP --output ../results/local)
done
