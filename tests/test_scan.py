import os
import sys

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scanner"))
import foldnine_scan as scan  # noqa: E402

REGION = "eu-central-1"


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing",
                 "AWS_DEFAULT_REGION": REGION}.items():
        monkeypatch.setenv(k, v)


@mock_aws
def test_finds_common_waste(tmp_path):
    ec2 = boto3.client("ec2", region_name=REGION)
    # gp2 volume attached to an instance
    image = ec2.describe_images()["Images"][0]["ImageId"]
    inst = ec2.run_instances(ImageId=image, MinCount=1, MaxCount=1, InstanceType="m5.large")["Instances"][0]
    vol = ec2.create_volume(AvailabilityZone=f"{REGION}a", Size=100, VolumeType="gp2")
    ec2.attach_volume(VolumeId=vol["VolumeId"], InstanceId=inst["InstanceId"], Device="/dev/sdf")
    # unattached gp3 volume
    ec2.create_volume(AvailabilityZone=f"{REGION}a", Size=50, VolumeType="gp3")
    # unused Elastic IP
    ec2.allocate_address(Domain="vpc")
    # NAT gateway in a VPC without an S3 gateway endpoint
    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    subnet = ec2.create_subnet(VpcId=vpc, CidrBlock="10.0.1.0/24")["Subnet"]["SubnetId"]
    eip = ec2.allocate_address(Domain="vpc")["AllocationId"]
    ec2.create_nat_gateway(SubnetId=subnet, AllocationId=eip)
    # log group with no retention
    boto3.client("logs", region_name=REGION).create_log_group(logGroupName="/app/forever")

    report = scan.run(boto3.Session(region_name=REGION), [REGION])
    checks = {f.check for f in report.findings}

    assert "gp2 volume can move to gp3" in checks
    assert "Unattached EBS volume" in checks
    assert "Unused Elastic IP" in checks
    assert "NAT gateway without S3 gateway endpoint" in checks
    assert "Log groups kept forever" in checks
    assert "Graviton / newer generation candidates" in checks

    gp2 = next(f for f in report.findings if f.resource.startswith(vol["VolumeId"]))
    assert gp2.check == "gp2 volume can move to gp3"
    assert gp2.monthly_saving_usd == pytest.approx(2.0)  # 100 GiB x $0.02
    gp2_total = sum(f.monthly_saving_usd for f in report.findings if f.check == "gp2 volume can move to gp3")
    unattached = next(f for f in report.findings if f.check == "Unattached EBS volume")
    assert unattached.monthly_saving_usd == pytest.approx(4.0)  # 50 GiB x $0.08
    eips = [f for f in report.findings if f.check == "Unused Elastic IP"]
    assert len(eips) == 1  # the NAT's address is associated
    assert eips[0].monthly_saving_usd == pytest.approx(3.65)
    assert report.total == pytest.approx(gp2_total + 4.0 + 3.65)

    md = scan.render_markdown(report)
    assert f"Estimated savings found: ${report.total:,.2f} per month" in md
    out = tmp_path / "r.md"
    assert scan.main(["--regions", REGION, "--output", str(out)]) == 0
    assert out.read_text().startswith("# FoldNine AWS quick cost scan")


@mock_aws
def test_s3_gateway_endpoint_clears_nat_finding():
    ec2 = boto3.client("ec2", region_name=REGION)
    vpc = ec2.create_vpc(CidrBlock="10.1.0.0/16")["Vpc"]["VpcId"]
    subnet = ec2.create_subnet(VpcId=vpc, CidrBlock="10.1.1.0/24")["Subnet"]["SubnetId"]
    rt = ec2.create_route_table(VpcId=vpc)["RouteTable"]["RouteTableId"]
    ec2.create_vpc_endpoint(VpcId=vpc, ServiceName=f"com.amazonaws.{REGION}.s3",
                            VpcEndpointType="Gateway", RouteTableIds=[rt])
    eip = ec2.allocate_address(Domain="vpc")["AllocationId"]
    ec2.create_nat_gateway(SubnetId=subnet, AllocationId=eip)

    report = scan.run(boto3.Session(region_name=REGION), [REGION])
    checks = {f.check for f in report.findings}
    assert "NAT gateway without S3 gateway endpoint" not in checks
    assert "NAT gateway (review)" in checks


@mock_aws
def test_empty_account_has_no_findings():
    report = scan.run(boto3.Session(region_name=REGION), [REGION])
    assert report.total == 0
