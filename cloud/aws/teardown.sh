#!/bin/bash
# Remove everything deploy.sh created: any running project instance and the bucket.
# Download what you need for the report BEFORE running this.
set -euo pipefail
export AWS_DEFAULT_REGION=${AWS_REGION:-us-east-1}
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=${BUCKET:-hotcold-tiering-$ACCOUNT}
IDS=$(aws ec2 describe-instances --filters Name=tag:project,Values=hotcold-tiering \
  Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)
[ -n "$IDS" ] && aws ec2 terminate-instances --instance-ids $IDS >/dev/null && echo "terminated $IDS"
aws s3 rb "s3://$BUCKET" --force && echo "deleted s3://$BUCKET"
