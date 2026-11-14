"""Execute the inspected AWS change set only with an explicit plan/budget."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

from global_preflight import write_json
from prepare_aws import aws
from run_singapore import ROOT, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget-usd", required=True, type=float)
    parser.add_argument("--confirm-plan-sha256", required=True)
    args = parser.parse_args()
    path = ROOT / "review/aws_plan.json"
    if sha256(path) != args.confirm_plan_sha256:
        raise ValueError("Budget approval does not match this exact reviewed AWS plan.")
    plan = json.loads(path.read_text())
    if args.budget_usd < plan["requested_budget_usd"]:
        raise ValueError("Plan exceeds the supplied budget; revise the plan before executing.")
    if aws("sts", "get-caller-identity")["Account"] != plan["account_id"]:
        raise ValueError("AWS account differs from the reviewed plan.")
    account_plan = aws("freetier", "get-account-plan-state", "--region", "us-east-1")
    if account_plan["accountPlanType"] != "FREE" or account_plan["accountPlanStatus"] != "ACTIVE":
        raise ValueError("User requires the active free plan; no automatic account upgrade is authorized.")
    if account_plan["accountPlanRemainingCredits"]["amount"] < args.budget_usd:
        raise ValueError("Remaining free-plan credits are below the declared attempt budget.")
    instance = aws("ec2", "describe-instance-types", "--region", plan["region"], "--instance-types", plan["instance_type"])["InstanceTypes"][0]
    if not instance.get("FreeTierEligible"):
        raise ValueError("Instance is not free-plan eligible; refusing to upgrade the account.")
    if datetime.now(timezone.utc) >= datetime.fromisoformat(plan["cloudformation"]["terminate_at_utc"]).replace(tzinfo=timezone.utc):
        raise ValueError("Termination deadline has expired; prepare a fresh bounded change set.")
    for receipt in [plan["bundle"], plan["template"]]:
        if sha256(ROOT / receipt["path"]) != receipt["sha256"]:
            raise ValueError("Prepared AWS bundle/template changed after review.")
    for receipt in plan["bundle_files"]:
        if sha256(ROOT / receipt["path"]) != receipt["sha256"]:
            raise ValueError("Source/code changed after preparation; rebuild and review the plan.")
    change_set = aws("cloudformation", "describe-change-set", "--region", plan["region"], "--change-set-name", plan["cloudformation"]["change_set_arn"])
    if change_set["Status"] != "CREATE_COMPLETE" or change_set["ExecutionStatus"] != "AVAILABLE":
        raise ValueError("AWS change set is not ready for one controlled execution.")
    bucket, prefix, region = plan["artifact_bucket"], plan["run_prefix"], plan["region"]
    probe = subprocess.run(["aws", "s3api", "head-bucket", "--bucket", bucket, "--expected-bucket-owner", plan["account_id"], "--region", region], capture_output=True, text=True)
    if probe.returncode:
        if "404" not in probe.stderr and "Not Found" not in probe.stderr:
            raise RuntimeError("Artifact bucket ownership/existence could not be safely established: " + probe.stderr)
        aws("s3api", "create-bucket", "--bucket", bucket, "--region", region, "--create-bucket-configuration", "LocationConstraint=" + region)
        aws("s3api", "put-public-access-block", "--bucket", bucket, "--region", region, "--public-access-block-configuration", json.dumps({"BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True}))
        aws("s3api", "put-bucket-encryption", "--bucket", bucket, "--region", region, "--server-side-encryption-configuration", json.dumps({"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}))
    public = aws("s3api", "get-public-access-block", "--bucket", bucket, "--region", region)["PublicAccessBlockConfiguration"]
    if not all(public.values()):
        raise ValueError("Artifact bucket does not block all public access.")
    try:
        rules = aws("s3api", "get-bucket-lifecycle-configuration", "--bucket", bucket, "--region", region)["Rules"]
    except subprocess.CalledProcessError as error:
        if "NoSuchLifecycleConfiguration" not in error.stderr:
            raise
        rules = []
    rule_id = "TemporaryUUID-" + prefix[-8:]
    if not any(rule["ID"] == rule_id for rule in rules):
        rules.append({"ID": rule_id, "Status": "Enabled", "Filter": {"Prefix": prefix + "/uuid128/"}, "Expiration": {"Days": 7},
            "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}})
        aws("s3api", "put-bucket-lifecycle-configuration", "--bucket", bucket, "--region", region, "--lifecycle-configuration", json.dumps({"Rules": rules}))
    subprocess.run(["aws", "s3", "cp", str(ROOT / plan["bundle"]["path"]), f"s3://{bucket}/{prefix}/input/job.tar.gz", "--region", region, "--only-show-errors"], check=True)
    aws("cloudformation", "execute-change-set", "--region", region, "--change-set-name", plan["cloudformation"]["change_set_arn"])
    write_json(ROOT / "review/aws_runtime/deployment.json", {"state": "change_set_execution_requested", "budget_usd": args.budget_usd,
        "plan_sha256": args.confirm_plan_sha256, "stack_name": plan["cloudformation"]["stack_name"],
        "artifacts": f"s3://{bucket}/{prefix}/", "terminate_at_utc": plan["cloudformation"]["terminate_at_utc"],
        "requested_at_utc": datetime.now(timezone.utc).isoformat()})
    print(json.dumps({"state": "execution_requested", "stack_name": plan["cloudformation"]["stack_name"], "artifacts": f"s3://{bucket}/{prefix}/"}), flush=True)


if __name__ == "__main__":
    main()
