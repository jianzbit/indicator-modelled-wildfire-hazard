"""Publication gates and AWS financial controls need explicit regression coverage."""

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import deploy_aws
from prepare_aws import template
from run_singapore import sha256


def test_aws_template_has_scoped_external_termination_and_no_inbound_access():
    resources = template()["Resources"]
    instance = resources["ComputeInstance"]["Properties"]
    assert instance["InstanceType"] == "m7i-flex.large"
    assert instance["InstanceInitiatedShutdownBehavior"] == "terminate"
    assert instance["MetadataOptions"]["HttpTokens"] == "required"
    disk = instance["BlockDeviceMappings"][0]["Ebs"]
    assert instance["BlockDeviceMappings"][0]["DeviceName"] == "/dev/xvda"
    assert disk["DeleteOnTermination"] and disk["Encrypted"] and disk["VolumeSize"] == 150
    assert resources["WorkerSecurityGroup"]["Properties"]["SecurityGroupIngress"] == []
    policy = resources["TerminationRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    assert len(policy) == 1 and policy[0]["Action"] == "ec2:TerminateInstances"
    assert policy[0]["Resource"]["Fn::Sub"].endswith("instance/${ComputeInstance}")
    schedule = resources["TerminationSchedule"]["Properties"]
    assert schedule["ScheduleExpression"]["Fn::Sub"] == "at(${TerminateAt})"
    assert schedule["FlexibleTimeWindow"]["Mode"] == "OFF"


@pytest.mark.parametrize("wrong_hash", [False, True])
def test_aws_deployment_refuses_unapproved_plan_or_insufficient_budget_without_cloud_calls(tmp_path, monkeypatch, wrong_hash):
    (tmp_path / "review").mkdir()
    plan = tmp_path / "review/aws_plan.json"
    plan.write_text(json.dumps({"requested_budget_usd": 20}))
    monkeypatch.setattr(deploy_aws, "ROOT", tmp_path)
    monkeypatch.setattr(deploy_aws, "aws", lambda *args: pytest.fail("No cloud call is permitted before budget/hash checks."))
    monkeypatch.setattr(sys, "argv", ["deploy_aws.py", "--budget-usd", "10", "--confirm-plan-sha256", "changed" if wrong_hash else sha256(plan)])
    with pytest.raises(ValueError, match="approval|budget"):
        deploy_aws.main()


def test_map_refuses_partial_global_delivery(tmp_path):
    from map_global import render
    (tmp_path / "summary.json").write_text(json.dumps({"complete": False}))
    (tmp_path / "identity.json").write_text("{}")
    with pytest.raises(ValueError, match="all source shards"):
        render(tmp_path, tmp_path / "missing-country.parquet")
