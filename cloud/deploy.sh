#!/bin/bash
# Deploy and run the full pipeline on Microsoft Azure (Blob Storage + one small VM).
# Run it from Azure Cloud Shell (Bash), which is already signed in:
#   bash cloud/deploy.sh
# Cost: paid from the Azure for Students credit (no card on that offer, so it can
# never bill you). One run uses a few cents of credit: a B-series VM for about
# 15 minutes, a public IP for outbound internet, and a few MB in Blob Storage.
# The VM is deleted as soon as the run ends; bash cloud/teardown.sh deletes everything.
# Optional overrides: LOCATION=swedencentral VM_SIZE=Standard_B2ats_v2 bash cloud/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."
RG=${RG:-hotcold-tiering-rg}
CONTAINER=tiering
VM=hotcold-run
SUB=$(az account show --query id -o tsv)
SA=${STORAGE_ACCOUNT:-hotcold$(echo "$SUB" | tr -d - | cut -c1-12)}
RUN_ID=$(date -u +%Y%m%dT%H%M%SZ)
SIZES=${VM_SIZE:-"Standard_B2ats_v2 Standard_B1s Standard_B1ms Standard_B2als_v2 Standard_B2s Standard_D2as_v5"}
echo "subscription: $(az account show --query name -o tsv)   run id: $RUN_ID"

echo "== 0. Register resource providers (first time only, about 1 min)"
for p in Microsoft.Storage Microsoft.Compute Microsoft.Network; do
  az provider register -n $p --wait >/dev/null
done

echo "== 1. Regions this subscription may use"
if [ -n "${LOCATION:-}" ]; then
  REGIONS=$LOCATION
else
  # Azure for Students limits regions with the policy "Allowed resource deployment regions".
  REGIONS=$(az policy assignment list --query "[].parameters" -o json 2>/dev/null | python3 -c '
import json, sys
out = []
for p in json.load(sys.stdin) or []:
    for k, v in (p or {}).items():
        if "location" in k.lower() or "region" in k.lower():
            out += [x for x in (v or {}).get("value", []) if isinstance(x, str)]
print(" ".join(dict.fromkeys(out)))' || true)
  [ -z "$REGIONS" ] && REGIONS="swedencentral germanywestcentral polandcentral francecentral switzerlandnorth uaenorth northeurope westeurope eastus"
fi
echo "allowed: $REGIONS"

echo "== 2. Pick the cheapest VM size that is offered here"
LOC=""; SIZE=""
for r in $REGIONS; do
  avail=$(az vm list-skus -l "$r" --resource-type virtualMachines \
          --query "[?length(restrictions)==\`0\`].name" -o tsv 2>/dev/null || true)
  for s in $SIZES; do
    if echo "$avail" | grep -qx "$s"; then LOC=$r; SIZE=$s; break 2; fi
  done
done
[ -z "$LOC" ] && { echo "No small VM size is offered in: $REGIONS. Try LOCATION=<region> VM_SIZE=<size>."; exit 1; }
echo "region $LOC, size $SIZE"

echo "== 3. Resource group and storage account $SA"
az group create -n "$RG" -l "$LOC" --tags project=hotcold-tiering -o none
if ! az storage account show -n "$SA" -g "$RG" -o none 2>/dev/null; then
  az storage account create -n "$SA" -g "$RG" -l "$LOC" --sku Standard_LRS --kind StorageV2 \
    --access-tier Hot --https-only true --min-tls-version TLS1_2 --allow-blob-public-access false \
    --tags project=hotcold-tiering -o none
fi
KEY=$(az storage account keys list -n "$SA" -g "$RG" --query "[0].value" -o tsv)
az storage container create -n $CONTAINER --account-name "$SA" --account-key "$KEY" -o none

echo "== 4. Upload raw dataset and code to Blob Storage"
az storage blob upload-batch -d $CONTAINER --destination-path raw -s data/raw --pattern "*.txt" \
  --account-name "$SA" --account-key "$KEY" --overwrite -o none
tar czf /tmp/code.tar.gz --exclude=__pycache__ src requirements.txt
az storage blob upload -c $CONTAINER -n code/code.tar.gz -f /tmp/code.tar.gz \
  --account-name "$SA" --account-key "$KEY" --overwrite -o none

echo "== 5. Launch the VM"
EXPIRY=$(date -u -d "+6 hours" +%Y-%m-%dT%H:%MZ)
SAS=$(az storage container generate-sas -n $CONTAINER --account-name "$SA" --account-key "$KEY" \
      --permissions racwl --expiry "$EXPIRY" --https-only -o tsv)
{ echo '#!/bin/bash'
  echo "BLOB='https://$SA.blob.core.windows.net/$CONTAINER'"
  echo "SAS='$SAS'"
  echo "RUN_ID='$RUN_ID'"
  tail -n +2 cloud/run_on_vm.sh; } > /tmp/hotcold-customdata.sh
launched=""
for s in $SIZE $SIZES; do
  echo "trying $s in $LOC ..."
  if az vm create -g "$RG" -n $VM -l "$LOC" --size "$s" \
      --image Canonical:ubuntu-24_04-lts:server:latest \
      --admin-username azureuser --generate-ssh-keys \
      --custom-data /tmp/hotcold-customdata.sh \
      --public-ip-address $VM-ip --public-ip-sku Standard --nsg $VM-nsg --nsg-rule NONE \
      --vnet-name hotcold-vnet --storage-sku StandardSSD_LRS \
      --os-disk-delete-option Delete --nic-delete-option Delete \
      --tags project=hotcold-tiering run_id="$RUN_ID" -o none; then
    launched=$s; break
  fi
  az vm delete -g "$RG" -n $VM --yes -o none 2>/dev/null || true
done
rm -f /tmp/hotcold-customdata.sh
[ -z "$launched" ] && { echo "Could not create a VM. Try another region: LOCATION=<region> bash cloud/deploy.sh"; exit 1; }
# Safety net: stop the VM one hour from now even if nobody deletes it.
az vm auto-shutdown -g "$RG" -n $VM --time "$(date -u -d '+1 hour' +%H%M)" -o none || true
echo "VM $VM ($launched, $LOC) is running the pipeline, run id $RUN_ID"

bash cloud/collect.sh "$RUN_ID"
