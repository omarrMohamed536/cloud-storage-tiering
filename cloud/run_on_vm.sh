#!/bin/bash
# Azure VM custom data (cloud-init runs it once as root at first boot).
# deploy.sh puts three lines in front of this file:
#   BLOB=https://<account>.blob.core.windows.net/tiering   SAS=<container SAS>   RUN_ID=<id>
# The VM downloads code and raw data from Blob Storage, runs the whole pipeline,
# uploads every output and the execution log, writes status/<run-id>.json and
# shuts down. deploy.sh then deletes the VM. No account key is on the VM: only a
# SAS token limited to the project container that expires after a few hours.
set -uo pipefail
LOG=/var/log/hotcold-run.log
exec > >(tee -a "$LOG") 2>&1

put() {  # put <local file> <blob name>
  curl -sS --fail --retry 5 --retry-delay 3 -X PUT -T "$1" \
    -H "x-ms-blob-type: BlockBlob" -H "x-ms-version: 2023-11-03" "$BLOB/$2?$SAS"
}
get() {  # get <blob name> <local file>
  mkdir -p "$(dirname "$2")"
  curl -sS --fail --retry 5 --retry-delay 3 -o "$2" -H "x-ms-version: 2023-11-03" "$BLOB/$1?$SAS"
}
put_dir() {  # put_dir <local dir> <blob prefix>
  (cd "$1" && find . -type f | sed 's|^\./||') | while read -r f; do put "$1/$f" "$2/$f"; done
}
finish() {
  rc=$?
  echo "exit code $rc at $(date -u +%FT%TZ)"
  put "$LOG" "logs/run-$RUN_ID.log" || true
  printf '{"run_id":"%s","exit_code":%d}\n' "$RUN_ID" "$rc" > /tmp/status.json
  put /tmp/status.json "status/$RUN_ID.json" || true
  shutdown -h +1 || true
}
trap finish EXIT
set -ex

echo "run $RUN_ID started $(date -u +%FT%TZ)"
META=$(curl -s --max-time 5 -H Metadata:true "http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01" || echo '{}')
echo "$META" > /tmp/meta.json
nproc; free -m

export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=600 update -q
apt-get -o DPkg::Lock::Timeout=600 install -y -q python3-venv python3-pip

mkdir -p /opt/hotcold && cd /opt/hotcold
get code/code.tar.gz /tmp/code.tar.gz
tar xzf /tmp/code.tar.gz
for f in access_Pop1.txt access_Pop2.txt vol_bytes_Pop1.txt vol_bytes_Pop2.txt; do
  get "raw/$f" "data/raw/$f"
done
python3 -m venv venv
./venv/bin/pip install -q -r requirements.txt
./venv/bin/python --version
./venv/bin/pip freeze | grep -iE "numpy|pandas|scikit|scipy|joblib"

T0=$(date +%s)
./venv/bin/python src/preprocess.py --input data/raw --output data/processed
T1=$(date +%s)
put_dir data/processed processed
cd src
../venv/bin/python train.py --train ../data/processed --model-dir ../models --output-dir ../results
T2=$(date +%s)
for POP in Pop1 Pop2; do
  ../venv/bin/python apply_tiering.py --raw ../data/raw --model-dir ../models --pop $POP --output ../results
done
T3=$(date +%s)
cd ..
./venv/bin/python - "$RUN_ID" $((T1-T0)) $((T2-T1)) $((T3-T2)) $((T3-T0)) <<'EOF'
import json, sys
try:
    meta = json.load(open("/tmp/meta.json"))
except ValueError:
    meta = {}
run_id, pre, train, inf, total = sys.argv[1], *map(int, sys.argv[2:])
price = None  # pay-as-you-go Linux price of this VM size in this region, from the Azure Retail Prices API
try:
    import urllib.parse, urllib.request
    flt = (f"serviceName eq 'Virtual Machines' and priceType eq 'Consumption' and "
           f"armSkuName eq '{meta.get('vmSize', '')}' and armRegionName eq '{meta.get('location', '')}'")
    url = "https://prices.azure.com/api/retail/prices?$filter=" + urllib.parse.quote(flt)
    items = json.load(urllib.request.urlopen(url, timeout=20))["Items"]
    lin = [i["retailPrice"] for i in items if "Windows" not in i["productName"]
           and "Spot" not in i["meterName"] and "Low Priority" not in i["meterName"] and i["unitOfMeasure"] == "1 Hour"]
    price = min(lin) if lin else None
except Exception as e:  # noqa: BLE001
    print("price lookup failed:", e)
json.dump({"run_id": run_id, "preprocess_s": pre, "train_eval_s": train, "inference_s": inf, "total_s": total,
           "vm_size": meta.get("vmSize", ""), "location": meta.get("location", ""),
           "python": sys.version.split()[0],
           "price_usd_per_hour": price}, open("results/cloud_timing.json", "w"))
EOF
cat results/cloud_timing.json
put_dir models models
put_dir results results
put_dir results "runs/$RUN_ID"
echo "RUN COMPLETE $RUN_ID"
