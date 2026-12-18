#!/bin/bash
# Deploy and run the full pipeline on AWS (S3 + one EC2 t3.micro).
# Run from AWS CloudShell (region us-east-1), which is already signed in:
#   bash cloud/deploy.sh
# Cost: t3.micro for about 10 minutes and a few MB in S3, inside the AWS Free Tier
# (new accounts: covered by the Free Tier credits). The instance terminates itself
# when the run ends; bash cloud/teardown.sh removes everything afterwards.
# Works in a normal account (creates its own IAM role) and in AWS Academy Learner Lab
# (uses the existing LabInstanceProfile).
set -euo pipefail
cd "$(dirname "$0")/.."
REGION=${AWS_REGION:-us-east-1}
export AWS_DEFAULT_REGION=$REGION
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=${BUCKET:-hotcold-tiering-$ACCOUNT}
ROLE=hotcold-tiering-ec2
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

echo "== 3. IAM role for the instance (access to this bucket only, no keys on the machine)"
if [ -n "${INSTANCE_PROFILE:-}" ]; then
  PROFILE=$INSTANCE_PROFILE
elif aws iam get-instance-profile --instance-profile-name LabInstanceProfile >/dev/null 2>&1; then
  PROFILE=LabInstanceProfile   # AWS Academy Learner Lab
else
  PROFILE=$ROLE
  if ! aws iam get-role --role-name $ROLE >/dev/null 2>&1; then
    aws iam create-role --role-name $ROLE --tags Key=project,Value=hotcold-tiering \
      --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  fi
  aws iam put-role-policy --role-name $ROLE --policy-name hotcold-tiering-s3 --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":[\"s3:ListBucket\"],\"Resource\":\"arn:aws:s3:::$BUCKET\"},
    {\"Effect\":\"Allow\",\"Action\":[\"s3:GetObject\",\"s3:PutObject\"],\"Resource\":\"arn:aws:s3:::$BUCKET/*\"}]}"
  if ! aws iam get-instance-profile --instance-profile-name $ROLE >/dev/null 2>&1; then
    aws iam create-instance-profile --instance-profile-name $ROLE >/dev/null
    aws iam add-role-to-instance-profile --instance-profile-name $ROLE --role-name $ROLE
    echo "waiting 15 s for the new role to propagate"; sleep 15
  fi
fi
echo "instance profile: $PROFILE"

echo "== 4. Launch $TYPE with $PROFILE"
AMI=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text)
sed "s/__BUCKET__/$BUCKET/" cloud/run_on_ec2.sh > /tmp/hotcold-userdata.sh
IID=""
for attempt in 1 2 3 4 5 6; do   # a brand-new instance profile can take a minute to become usable
IID=$(aws ec2 run-instances --image-id "$AMI" --instance-type "$TYPE" \
  --iam-instance-profile Name="$PROFILE" \
  --instance-initiated-shutdown-behavior terminate \
  --metadata-options HttpTokens=required \
  --user-data file:///tmp/hotcold-userdata.sh \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=hotcold-tiering-run},{Key=project,Value=hotcold-tiering}]' \
  --query 'Instances[0].InstanceId' --output text) && break
echo "launch failed (attempt $attempt), retrying in 15 s"; sleep 15
done
[ -z "$IID" ] && { echo "Could not launch the instance."; exit 1; }
echo "instance $IID launched; waiting for it to finish (usually 6-12 min)..."
aws ec2 wait instance-running --instance-ids "$IID"
for i in 1 2 3; do   # each wait gives up after 10 min
  aws ec2 wait instance-terminated --instance-ids "$IID" && break
done

echo "== 5. Download results"
mkdir -p results/cloud
aws s3 cp "s3://$BUCKET/results/" results/cloud/ --recursive
aws s3 cp "s3://$BUCKET/logs/" results/cloud/logs/ --recursive
cat results/cloud/cloud_timing.json
cat results/cloud/summary.csv
echo "Done. Outputs in results/cloud and s3://$BUCKET/"
