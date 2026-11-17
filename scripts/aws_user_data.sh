#!/bin/bash
# CloudFormation Fn::Sub template. Contains resource references, never credentials.
set -euo pipefail
mkdir -p /opt/wildfire
cd /opt/wildfire
exec > >(tee -a /var/log/wildfire-bootstrap.log) 2>&1
export AWS_DEFAULT_REGION='${AWS::Region}'
export AWS_PAGER=''

finish() {
  job_status=$?
  trap - EXIT
  set +e
  printf '{"exit_code":%s}\n' "$job_status" > completion.json
  aws s3 sync results/global 's3://${ArtifactBucket}/${RunPrefix}/results' --exclude run.lock --only-show-errors
  aws s3 sync data/global_ids 's3://${ArtifactBucket}/${RunPrefix}/uuid128' --exclude '*' --include '*.uuid128' --only-show-errors
  aws s3 cp completion.json 's3://${ArtifactBucket}/${RunPrefix}/completion.json' --only-show-errors
  aws s3 cp /var/log/wildfire-bootstrap.log 's3://${ArtifactBucket}/${RunPrefix}/bootstrap.log' --only-show-errors
  if [ "$job_status" -ne 0 ]; then
    # Keep a failed bootstrap reachable briefly for bounded diagnostics, then
    # retry preserving its log before the instance terminates.
    sleep 300
    aws s3 cp /var/log/wildfire-bootstrap.log 's3://${ArtifactBucket}/${RunPrefix}/bootstrap.log' --only-show-errors
  fi
  /sbin/shutdown -h now
  exit "$job_status"
}
trap finish EXIT
# Independent OS timer, in addition to the external one-time EC2 termination schedule.
/sbin/shutdown -h +1440
aws --version
aws sts get-caller-identity --query Account --output text
# Amazon Linux provides AWS CLI before package installation, so early errors
# can be retained in the private artifact prefix as well.
aws s3 cp /var/log/wildfire-bootstrap.log 's3://${ArtifactBucket}/${RunPrefix}/bootstrap.log' --only-show-errors
dnf install -y python3.12 python3.12-pip
aws s3 cp 's3://${ArtifactBucket}/${RunPrefix}/input/job.tar.gz' job.tar.gz --only-show-errors
printf '%s  job.tar.gz\n' '${BundleSha256}' | sha256sum --check -
tar -xzf job.tar.gz
python3.12 -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -r requirements-pilot.lock.txt -r requirements-map.lock.txt
mkdir -p results/global data/global_ids
aws s3 sync 's3://${ArtifactBucket}/${RunPrefix}/results/partitions' results/global/partitions --only-show-errors
aws s3 sync 's3://${ArtifactBucket}/${RunPrefix}/uuid128' data/global_ids --only-show-errors
.venv/bin/python -m pytest -q tests/test_global.py tests/test_global_ids.py --junitxml=results/global/cloud_tests.xml
timeout --signal=TERM --kill-after=120s 22h .venv/bin/python -u scripts/run_global.py \
  --workers 2 --id-audit-directory data/global_ids \
  --checkpoint-s3-prefix 's3://${ArtifactBucket}/${RunPrefix}'
