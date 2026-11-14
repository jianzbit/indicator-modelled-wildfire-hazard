"""Create a reviewable AWS template and private job bundle; provision nothing."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

from global_preflight import write_json
from run_singapore import ROOT, sha256


def aws(*arguments):
    result = subprocess.run(["aws", *arguments, "--output", "json"], check=True, capture_output=True, text=True)
    return json.loads(result.stdout) if result.stdout.strip() else {}


def price(service, filters, unit):
    arguments = ["pricing", "get-products", "--region", "us-east-1", "--service-code", service, "--filters"]
    arguments += ["Type=TERM_MATCH,Field=" + name + ",Value=" + value for name, value in filters.items()]
    response = aws(*arguments, "--max-results", "50")
    prices = []
    for item in response["PriceList"]:
        item = json.loads(item)
        for term in item["terms"].get("OnDemand", {}).values():
            for dimension in term["priceDimensions"].values():
                if dimension["unit"] == unit:
                    prices.append({"usd": float(dimension["pricePerUnit"]["USD"]),
                        "unit": unit, "description": dimension["description"], "effective_date": term["effectiveDate"]})
    if len(prices) != 1:
        raise ValueError("Ambiguous/missing current AWS price: " + str(prices))
    return prices[0]


def template():
    ref = lambda value: {"Ref": value}
    attr = lambda resource, name: {"Fn::GetAtt": [resource, name]}
    sub = lambda value: {"Fn::Sub": value}
    trust = lambda service: {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": service}, "Action": "sts:AssumeRole"}]}
    return {"AWSTemplateFormatVersion": "2010-09-09",
        "Description": "Owner-private global CSIRO/Overture computation; one bounded EC2 worker; no BIT integration.",
        "Parameters": {name: {"Type": "String"} for name in ["ArtifactBucket", "RunPrefix", "BundleSha256", "ImageId", "VpcId", "SubnetId", "TerminateAt"]},
        "Resources": {
            "WorkerRole": {"Type": "AWS::IAM::Role", "Properties": {
                "AssumeRolePolicyDocument": trust("ec2.amazonaws.com"),
                "ManagedPolicyArns": ["arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"],
                "Policies": [{"PolicyName": "PrivateRunArtifactsOnly", "PolicyDocument": {"Version": "2012-10-17", "Statement": [
                    {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"], "Resource": sub("arn:aws:s3:::${ArtifactBucket}/${RunPrefix}/*")},
                    {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": sub("arn:aws:s3:::${ArtifactBucket}"),
                     "Condition": {"StringLike": {"s3:prefix": [sub("${RunPrefix}"), sub("${RunPrefix}/*")]}}},
                    {"Effect": "Allow", "Action": "s3:GetBucketLocation", "Resource": sub("arn:aws:s3:::${ArtifactBucket}")}
                ]}}]}},
            "WorkerProfile": {"Type": "AWS::IAM::InstanceProfile", "Properties": {"Roles": [ref("WorkerRole")]}},
            "WorkerSecurityGroup": {"Type": "AWS::EC2::SecurityGroup", "Properties": {
                "GroupDescription": "No inbound connections; package and S3/SSM outbound access only", "VpcId": ref("VpcId"),
                "SecurityGroupIngress": [], "SecurityGroupEgress": [
                    {"IpProtocol": "tcp", "FromPort": port, "ToPort": port, "CidrIp": "0.0.0.0/0"} for port in (80, 443)]}},
            "ComputeInstance": {"Type": "AWS::EC2::Instance", "Properties": {
                "ImageId": ref("ImageId"), "InstanceType": "m7i-flex.large",
                "IamInstanceProfile": ref("WorkerProfile"), "InstanceInitiatedShutdownBehavior": "terminate",
                "MetadataOptions": {"HttpTokens": "required", "HttpEndpoint": "enabled", "HttpPutResponseHopLimit": 1},
                "NetworkInterfaces": [{"DeviceIndex": "0", "AssociatePublicIpAddress": True, "SubnetId": ref("SubnetId"), "GroupSet": [ref("WorkerSecurityGroup")]}],
                "BlockDeviceMappings": [{"DeviceName": "/dev/xvda", "Ebs": {"VolumeType": "gp3", "VolumeSize": 150, "Encrypted": True, "DeleteOnTermination": True}}],
                "Tags": [{"Key": "Name", "Value": "jianzbit-wildfire-global"}, {"Key": "Owner", "Value": "jianzbit"},
                    {"Key": "RunId", "Value": ref("RunPrefix")}],
                "UserData": {"Fn::Base64": sub((ROOT / "scripts/aws_user_data.sh").read_text())}}},
            "TerminationRole": {"Type": "AWS::IAM::Role", "Properties": {
                "AssumeRolePolicyDocument": {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "scheduler.amazonaws.com"},
                    "Action": "sts:AssumeRole", "Condition": {"StringEquals": {"aws:SourceAccount": ref("AWS::AccountId")}}}]},
                "Policies": [{"PolicyName": "TerminateOnlyThisWorker", "PolicyDocument": {"Version": "2012-10-17", "Statement": [{
                    "Effect": "Allow", "Action": "ec2:TerminateInstances", "Resource": sub("arn:aws:ec2:${AWS::Region}:${AWS::AccountId}:instance/${ComputeInstance}")}]}}]}},
            "TerminationSchedule": {"Type": "AWS::Scheduler::Schedule", "Properties": {
                "ScheduleExpression": sub("at(${TerminateAt})"), "ScheduleExpressionTimezone": "UTC",
                "FlexibleTimeWindow": {"Mode": "OFF"},
                "Target": {"Arn": "arn:aws:scheduler:::aws-sdk:ec2:terminateInstances", "RoleArn": attr("TerminationRole", "Arn"),
                    "Input": sub('{"InstanceIds":["${ComputeInstance}"]}'), "RetryPolicy": {"MaximumRetryAttempts": 2, "MaximumEventAgeInSeconds": 300}}}}
        },
        "Outputs": {"InstanceId": {"Value": ref("ComputeInstance")},
            "Artifacts": {"Value": sub("s3://${ArtifactBucket}/${RunPrefix}/")}}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "review/aws_runtime")
    parser.add_argument("--create-review-change-set", action="store_true")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    manifest_path = ROOT / "data/source/global/building_manifest.json"
    countries_path = ROOT / "data/source/global/country_snapshot.json"
    manifest, countries = json.loads(manifest_path.read_text()), json.loads(countries_path.read_text())
    if sha256(countries_path.with_name("country_territories.parquet")) != countries["sha256"]:
        raise ValueError("Country input does not match its capture receipt.")
    account = aws("sts", "get-caller-identity")["Account"]
    account_plan = aws("freetier", "get-account-plan-state", "--region", "us-east-1")
    if account_plan["accountPlanType"] != "FREE" or account_plan["accountPlanStatus"] != "ACTIVE":
        raise ValueError("This proposal requires the user's unchanged active free plan.")
    instance = aws("ec2", "describe-instance-types", "--region", "us-west-2", "--instance-types", "m7i-flex.large")["InstanceTypes"][0]
    if not instance.get("FreeTierEligible"):
        raise ValueError("Selected instance is not free-plan eligible.")
    image = aws("ssm", "get-parameter", "--region", "us-west-2", "--name", "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64")["Parameter"]["Value"]
    image_info = aws("ec2", "describe-images", "--region", "us-west-2", "--image-ids", image)["Images"][0]
    if image_info["OwnerId"] != "137112412989" or image_info["Architecture"] != "x86_64" or image_info["RootDeviceName"] != "/dev/xvda" or not image_info.get("FreeTierEligible"):
        raise ValueError("Unexpected official Amazon Linux image identity/root device/eligibility.")
    compute = price("AmazonEC2", {"instanceType": "m7i-flex.large", "location": "US West (Oregon)", "operatingSystem": "Linux", "tenancy": "Shared", "preInstalledSw": "NA", "capacitystatus": "Used"}, "Hrs")
    ebs = price("AmazonEC2", {"volumeApiName": "gp3", "location": "US West (Oregon)", "productFamily": "Storage"}, "GB-Mo")
    paths = [*ROOT.glob("scripts/*.py"), ROOT / "scripts/aws_user_data.sh", *ROOT.glob("tests/*.py"),
        ROOT / "requirements-pilot.lock.txt", ROOT / "requirements-map.lock.txt", ROOT / "config/sources.json", ROOT / "config/input_lock.json",
        *ROOT.glob("data/source/*.tif"), manifest_path, countries_path, countries_path.with_name("country_territories.parquet")]
    files = sorted(set(paths))
    bundle = args.directory / "job.tar.gz"
    with tarfile.open(bundle, "w:gz") as archive:
        for path in files:
            archive.add(path, arcname=str(path.relative_to(ROOT)), recursive=False)
    template_path = args.directory / "cloudformation.json"
    write_json(template_path, template())
    plan = {"status": "prepared_not_launched", "account_id": account, "region": "us-west-2",
        "account_plan_required": "FREE", "free_tier_instance_eligible": True,
        "instance_type": "m7i-flex.large", "vcpus": 2, "memory_gib": 8, "workers": 2,
        "ebs_gib": 150, "max_instance_hours": 24, "worker_command_timeout_hours": 22,
        "compute_price": compute, "ebs_price": ebs, "public_ipv4_usd_per_hour": 0.005,
        "max_24h_compute_ebs_ipv4_estimate_usd": 24 * compute["usd"] + 150 * ebs["usd"] * 24 / 730 + 24 * 0.005,
        "requested_budget_usd": 5, "cost_limits": "Use existing free-plan credits only; never upgrade the account. 24-hour external termination plus OS timer; excludes S3 storage/requests and is not an invoice-level hard cap.",
        "source_release": manifest["release"], "source_rows": manifest["rows"], "source_shards": manifest["file_count"],
        "manifest_sha256": sha256(manifest_path), "country_snapshot_sha256": countries["sha256"],
        "image_id": image, "image_name": image_info["Name"], "vpc_id": "vpc-0ec36e444e17b33eb", "subnet_id": "subnet-0ba61e0246b49f03a",
        "artifact_bucket": "jianzbit-wildfire-" + account + "-usw2", "run_prefix": "20261114-global-" + sha256(manifest_path)[:8] + "-" + sha256(bundle)[:8],
        "bundle": {"path": str(bundle.relative_to(ROOT)), "bytes": bundle.stat().st_size, "sha256": sha256(bundle)},
        "template": {"path": str(template_path.relative_to(ROOT)), "sha256": sha256(template_path)},
        "bundle_files": [{"path": str(path.relative_to(ROOT)), "sha256": sha256(path)} for path in files],
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "outputs": ["One combined global hazard/exposure map", "Country and cell building counts/shares with unknown coverage", "Exact global UUID distinct audit", "Source/code/runtime/QA receipts"],
        "privacy": "Private owner account S3, private jianzbit GitHub staging; no BIT transfer or merge."}
    aws("cloudformation", "validate-template", "--region", "us-west-2", "--template-body", "file://" + str(template_path))
    plan["cloudformation_template_validation"] = "passed"
    if args.create_review_change_set:
        termination = (datetime.now(timezone.utc) + timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%S")
        parameters = {"ArtifactBucket": plan["artifact_bucket"], "RunPrefix": plan["run_prefix"],
            "BundleSha256": sha256(bundle), "ImageId": image, "VpcId": plan["vpc_id"], "SubnetId": plan["subnet_id"], "TerminateAt": termination}
        parameter_path = args.directory / "parameters.json"
        write_json(parameter_path, [{"ParameterKey": key, "ParameterValue": value} for key, value in parameters.items()])
        stack_name = "jianzbit-wildfire-" + sha256(bundle)[:10]
        response = aws("cloudformation", "create-change-set", "--region", "us-west-2", "--stack-name", stack_name,
            "--change-set-name", "review-before-paid-execution", "--change-set-type", "CREATE", "--capabilities", "CAPABILITY_IAM",
            "--template-body", "file://" + str(template_path), "--parameters", "file://" + str(parameter_path),
            "--description", "Review only; no resources provisioned until explicit budget approval and execution.")
        plan["cloudformation"] = {"stack_name": stack_name, "change_set_arn": response["Id"],
            "stack_arn": response["StackId"], "terminate_at_utc": termination,
            "state": "change_set_created_not_executed"}
    write_json(ROOT / "review/aws_plan.json", plan)
    print(json.dumps({key: value for key, value in plan.items() if key != "bundle_files"}), flush=True)


if __name__ == "__main__":
    main()
