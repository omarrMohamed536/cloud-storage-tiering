#!/bin/bash
# Wait for a run to finish, download its results, then delete the VM.
# deploy.sh calls it; run it again yourself if Cloud Shell timed out while waiting:
#   bash cloud/collect.sh            # latest run
#   bash cloud/collect.sh <run-id>
set -euo pipefail
cd "$(dirname "$0")/.."
RG=${RG:-hotcold-tiering-rg}
CONTAINER=tiering
VM=hotcold-run
SUB=$(az account show --query id -o tsv)
SA=${STORAGE_ACCOUNT:-hotcold$(echo "$SUB" | tr -d - | cut -c1-12)}
KEY=$(az storage account keys list -n "$SA" -g "$RG" --query "[0].value" -o tsv)
RUN_ID=${1:-$(az vm show -g "$RG" -n $VM --query "tags.run_id" -o tsv 2>/dev/null || true)}
[ -z "$RUN_ID" ] && { echo "Give the run id: bash cloud/collect.sh <run-id>"; exit 1; }
AZ="--account-name $SA --account-key $KEY"

echo "== Waiting for run $RUN_ID (usually 10-15 min; this checks every 30 s)"
for i in $(seq 1 90); do
  if [ "$(az storage blob exists -c $CONTAINER -n "status/$RUN_ID.json" $AZ --query exists -o tsv)" = "true" ]; then
    break
  fi
  printf '.'; sleep 30
done
echo
az storage blob download -c $CONTAINER -n "status/$RUN_ID.json" -f /tmp/status.json $AZ -o none \
  || { echo "Run not finished yet. Run bash cloud/collect.sh $RUN_ID again later."; exit 1; }
cat /tmp/status.json

echo "== Deleting the VM, its disk, network card and public IP"
az vm delete -g "$RG" -n $VM --yes -o none 2>/dev/null || true
az network public-ip delete -g "$RG" -n $VM-ip -o none 2>/dev/null || true

echo "== Downloading results to results/cloud"
rm -rf /tmp/hotcold-dl results/cloud && mkdir -p /tmp/hotcold-dl results/cloud/logs
az storage blob download-batch -d /tmp/hotcold-dl -s $CONTAINER --pattern "runs/$RUN_ID/*" $AZ -o none
az storage blob download -c $CONTAINER -n "logs/run-$RUN_ID.log" -f "results/cloud/logs/run-$RUN_ID.log" $AZ -o none
cp -r /tmp/hotcold-dl/runs/"$RUN_ID"/. results/cloud/ 2>/dev/null || true
if ! grep -q '"exit_code": *0' /tmp/status.json; then
  echo "The run FAILED. Last lines of the log:"; tail -n 30 "results/cloud/logs/run-$RUN_ID.log"; exit 1
fi
cat results/cloud/cloud_timing.json; echo
cat results/cloud/summary.csv
(cd results && zip -qr ../cloud_results.zip cloud)

READ_SAS=$(az storage container generate-sas -n $CONTAINER $AZ --permissions rl \
  --expiry "$(date -u -d '+7 days' +%Y-%m-%dT%H:%MZ)" --https-only -o tsv)
echo
echo "Done. Results are in results/cloud and in https://$SA.blob.core.windows.net/$CONTAINER/"
echo "Download cloud_results.zip: Cloud Shell toolbar > Manage files > Download > cloud-storage-tiering/cloud_results.zip"
echo "Read-only link for the dashboard (valid 7 days, keep it private):"
echo "https://$SA.blob.core.windows.net/$CONTAINER?$READ_SAS"
