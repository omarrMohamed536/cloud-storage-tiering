#!/bin/bash
# Remove everything deploy.sh created: any project instance, the bucket and the IAM role.
# Download what you need for the report BEFORE running this.
set -euo pipefail
export AWS_DEFAULT_REGION=${AWS_REGION:-us-east-1}
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=${BUCKET:-hotcold-tiering-$ACCOUNT}
IDS=$(aws ec2 describe-instances --filters Name=tag:project,Values=hotcold-tiering \
  Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)
[ -n "$IDS" ] && aws ec2 terminate-instances --instance-ids $IDS >/dev/null && echo "terminated $IDS"
aws s3 rb "s3://$BUCKET" --force && echo "deleted s3://$BUCKET" || echo "bucket s3://$BUCKET not found"
ROLE=hotcold-tiering-ec2
if aws iam get-instance-profile --instance-profile-name $ROLE >/dev/null 2>&1; then
  aws iam remove-role-from-instance-profile --instance-profile-name $ROLE --role-name $ROLE || true
  aws iam delete-instance-profile --instance-profile-name $ROLE
  aws iam delete-role-policy --role-name $ROLE --policy-name hotcold-tiering-s3 || true
  aws iam delete-role --role-name $ROLE && echo "deleted IAM role $ROLE"
fi
