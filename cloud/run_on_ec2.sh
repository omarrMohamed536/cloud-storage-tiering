#!/bin/bash
# EC2 user-data: runs the whole pipeline on the instance, writes every output
# and the execution log to S3, then shuts the instance down (it is launched with
# shutdown behaviour = terminate, so nothing keeps running afterwards).
# deploy.sh replaces __BUCKET__ before launch.
set -euxo pipefail
BUCKET=__BUCKET__
RUN_ID=$(date -u +%Y%m%dT%H%M%SZ)
LOG=/var/log/hotcold-run.log
exec > >(tee -a "$LOG") 2>&1
trap 'aws s3 cp "$LOG" "s3://$BUCKET/logs/run-$RUN_ID.log" || true; shutdown -h now' EXIT

echo "instance: $(curl -s http://169.254.169.254/latest/meta-data/instance-type 2>/dev/null || true)"
dnf install -y -q python3.11 python3.11-pip
mkdir -p /opt/hotcold && cd /opt/hotcold
aws s3 cp "s3://$BUCKET/code/" . --recursive --quiet
aws s3 cp "s3://$BUCKET/raw/" data/raw/ --recursive --quiet
python3.11 -m venv venv && ./venv/bin/pip install -q -r requirements.txt
nproc; free -m; ./venv/bin/pip freeze | grep -iE "numpy|pandas|scikit|scipy|joblib"

T0=$(date +%s)
./venv/bin/python src/preprocess.py --input data/raw --output data/processed
T1=$(date +%s)
aws s3 cp data/processed/ "s3://$BUCKET/processed/" --recursive
cd src
../venv/bin/python train.py --train ../data/processed --model-dir ../models --output-dir ../results
T2=$(date +%s)
for POP in Pop1 Pop2; do
  ../venv/bin/python apply_tiering.py --raw ../data/raw --model-dir ../models --pop $POP --output ../results
done
T3=$(date +%s)
cd ..
printf '{"run_id":"%s","preprocess_s":%d,"train_eval_s":%d,"inference_s":%d,"total_s":%d}\n' \
  "$RUN_ID" $((T1-T0)) $((T2-T1)) $((T3-T2)) $((T3-T0)) > results/cloud_timing.json
cat results/cloud_timing.json
aws s3 cp models/ "s3://$BUCKET/models/" --recursive
aws s3 cp results/ "s3://$BUCKET/results/" --recursive
aws s3 cp results/ "s3://$BUCKET/runs/$RUN_ID/" --recursive
echo "RUN COMPLETE $RUN_ID"
