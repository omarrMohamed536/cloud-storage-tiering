#!/bin/bash
# Delete EVERYTHING deploy.sh created: the whole resource group (storage account,
# data, results, VM, network). Download cloud_results.zip and take the report
# screenshots BEFORE running this. After this, nothing is left that could use credit.
set -euo pipefail
RG=${RG:-hotcold-tiering-rg}
az group delete -n "$RG" --yes
echo "deleted resource group $RG"
az group list --tag project=hotcold-tiering -o table
