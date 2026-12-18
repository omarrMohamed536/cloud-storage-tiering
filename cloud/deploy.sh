#!/bin/bash
# Deploy and run the full pipeline on AWS (S3 + one EC2 t3.micro).
# Run from AWS CloudShell or any shell with the AWS CLI and your lab/session
# credentials (AWS Academy Learner Lab: copy them from "AWS Details").
#   bash cloud/deploy.sh
# Cost: t3.micro and the few MB stored in S3 are inside the AWS Free Tier;
# in Learner Lab they are paid from the lab credit, not by you.
# The instance terminates itself when the run ends.
set -euo pipefail
cd "$(dirname "$0")/.."
REGION=${AWS_REGION:-us-east-1}
export AWS_DEFAULT_REGION=$REGION
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=${BUCKET:-hotcold-tiering-$ACCOUNT}
PROFILE=${INSTANCE_PROFILE:-LabInstanceProfile}   # Learner Lab default; see README otherwise
TYPE=${INSTANCE_TYPE:-t3.micro}

echo "== 1. S3 bucket s3://$BUCKET ($REGION)"
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  aws s3api create-bucket --bucket "$BUCKET" >/dev/null
fi
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging 'TagSet=[{Key=project,Value=hotcold-tiering}]'

echo "== 2. Upload raw dataset and code"
aws s3 cp data/raw/ "s3://$BUCKET/raw/" --recursive --exclude "*" --include "*.txt"
aws s3 cp src/ "s3://$BUCKET/code/src/" --recursive --exclude "__pycache__/*"
aws s3 cp requirements.txt "s3://$BUCKET/code/requirements.txt"

echo "== 3. Launch $TYPE with $PROFILE"
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text)
sed "s/__BUCKET__/$BUCKET/" cloud/run_on_ec2.sh > /tmp/hotcold-userdata.sh
IID=$(aws ec2 run-instances --image-id "$AMI" --instance-type "$TYPE" \
  --iam-instance-profile Name="$PROFILE" \
  --instance-initiated-shutdown-behavior terminate \
  --metadata-options HttpTokens=required \
  --user-data file:///tmp/hotcold-userdata.sh \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=hotcold-tiering-run},{Key=project,Value=hotcold-tiering}]' \
  --query 'Instances[0].InstanceId' --output text)
echo "instance $IID launched; waiting for it to finish (usually 6-12 min)..."
aws ec2 wait instance-running --instance-ids "$IID"
aws ec2 wait instance-terminated --instance-ids "$IID" || aws ec2 wait instance-terminated --instance-ids "$IID"

echo "== 4. Download results"
mkdir -p results/cloud
aws s3 cp "s3://$BUCKET/results/" results/cloud/ --recursive
aws s3 cp "s3://$BUCKET/logs/" results/cloud/logs/ --recursive
cat results/cloud/cloud_timing.json
cat results/cloud/summary.csv
echo "Done. Outputs in results/cloud and s3://$BUCKET/"
