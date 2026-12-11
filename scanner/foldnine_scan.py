#!/usr/bin/env python3
"""FoldNine quick AWS cost scan.

Read-only. Finds the most common, easy-to-fix sources of AWS waste and writes
a Markdown report with an estimated monthly saving for each finding.

Checks:
  1. gp2 volumes that can move to gp3 (20% cheaper per GB)
  2. EBS volumes not attached to anything
  3. Elastic IP addresses not associated with anything
  4. EBS snapshots older than N days
  5. NAT gateways in VPCs without a free S3 gateway endpoint
  6. EKS clusters running a Kubernetes version in extended support
  7. CloudWatch log groups that keep logs forever
  8. Running EC2 instances on older x86 families (Graviton / newer generation candidates)

Prices are us-east-1 list prices and are estimates. Check them against the
client's region and real bill before putting them in front of a client.

Usage:
  # with your own credentials / profile
  python foldnine_scan.py --profile client-demo --regions eu-central-1 us-east-1

  # through the client's read-only role
  python foldnine_scan.py --role-arn arn:aws:iam::123456789012:role/FoldNineCostAuditReadOnly \
      --external-id INV-2026-001-x7k2p9 --output report.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from dataclasses import asdict, dataclass, field

import boto3
from botocore.exceptions import BotoCoreError, ClientError

HOURS_PER_MONTH = 730

# us-east-1 list prices, USD. Estimates only.
PRICE = {
    "ebs_gb_month": {"gp2": 0.10, "gp3": 0.08, "io1": 0.125, "io2": 0.125, "st1": 0.045, "sc1": 0.015, "standard": 0.05},
    "snapshot_gb_month": 0.05,
    "public_ipv4_hour": 0.005,
    "nat_hour": 0.045,
    "nat_gb": 0.045,
    "eks_extended_extra_hour": 0.50,  # $0.60 extended vs $0.10 standard
    "logs_gb_month": 0.03,
}

OLD_X86_FAMILIES = {"t2", "m4", "m5", "c4", "c5", "r4", "r5", "m5a", "c5a", "r5a", "t3", "t3a"}


@dataclass
class Finding:
    check: str
    region: str
    resource: str
    detail: str
    monthly_saving_usd: float = 0.0
    effort: str = "low"
    risk: str = "low"
    fix: str = ""


@dataclass
class Report:
    account: str = ""
    regions: list = field(default_factory=list)
    findings: list = field(default_factory=list)
    errors: list = field(default_factory=list)

    def add(self, finding: Finding) -> None:
        self.findings.append(finding)

    @property
    def total(self) -> float:
        return round(sum(f.monthly_saving_usd for f in self.findings), 2)


# ---------------------------------------------------------------- session

def make_session(profile: str | None, role_arn: str | None, external_id: str | None) -> boto3.Session:
    base = boto3.Session(profile_name=profile) if profile else boto3.Session()
    if not role_arn:
        return base
    params = {"RoleArn": role_arn, "RoleSessionName": "foldnine-cost-audit"}
    if external_id:
        params["ExternalId"] = external_id
    creds = base.client("sts").assume_role(**params)["Credentials"]
    return boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )


def enabled_regions(session: boto3.Session) -> list[str]:
    ec2 = session.client("ec2", region_name="us-east-1")
    resp = ec2.describe_regions(Filters=[{"Name": "opt-in-status", "Values": ["opt-in-not-required", "opted-in"]}])
    return sorted(r["RegionName"] for r in resp["Regions"])


def paginate(client, op: str, key: str, **kwargs):
    if client.can_paginate(op):
        for page in client.get_paginator(op).paginate(**kwargs):
            yield from page.get(key, [])
    else:
        yield from getattr(client, op)(**kwargs).get(key, [])


def name_tag(tags) -> str:
    for t in tags or []:
        if t.get("Key") == "Name":
            return t.get("Value", "")
    return ""


def label(resource_id: str, tags) -> str:
    name = name_tag(tags)
    return f"{resource_id} ({name})" if name else resource_id


# ---------------------------------------------------------------- checks

def check_ebs(session, region, report: Report) -> None:
    ec2 = session.client("ec2", region_name=region)
    for vol in paginate(ec2, "describe_volumes", "Volumes"):
        vid, size, vtype = vol["VolumeId"], vol["Size"], vol["VolumeType"]
        res = label(vid, vol.get("Tags"))
        if vol["State"] == "available":
            price = PRICE["ebs_gb_month"].get(vtype, 0.10)
            report.add(Finding(
                check="Unattached EBS volume",
                region=region, resource=res,
                detail=f"{size} GiB {vtype}, not attached to any instance",
                monthly_saving_usd=round(size * price, 2),
                effort="low", risk="medium",
                fix=f"aws ec2 create-snapshot --volume-id {vid} --region {region}  # then: aws ec2 delete-volume --volume-id {vid} --region {region}",
            ))
        elif vtype == "gp2":
            saving = size * (PRICE["ebs_gb_month"]["gp2"] - PRICE["ebs_gb_month"]["gp3"])
            note = ""
            if size > 1000:
                note = "; gp2 baseline here is above 3,000 IOPS, set --iops to match before switching"
            report.add(Finding(
                check="gp2 volume can move to gp3",
                region=region, resource=res,
                detail=f"{size} GiB gp2{note}",
                monthly_saving_usd=round(saving, 2),
                effort="low", risk="low",
                fix=f"aws ec2 modify-volume --volume-id {vid} --volume-type gp3 --region {region}",
            ))


def check_eips(session, region, report: Report) -> None:
    ec2 = session.client("ec2", region_name=region)
    for addr in ec2.describe_addresses().get("Addresses", []):
        if addr.get("AssociationId"):
            continue
        alloc = addr.get("AllocationId", addr.get("PublicIp", "?"))
        report.add(Finding(
            check="Unused Elastic IP",
            region=region, resource=f"{addr.get('PublicIp')} ({alloc})",
            detail="Allocated but not associated with any resource",
            monthly_saving_usd=round(PRICE["public_ipv4_hour"] * HOURS_PER_MONTH, 2),
            effort="low", risk="low",
            fix=f"aws ec2 release-address --allocation-id {alloc} --region {region}",
        ))


def check_snapshots(session, region, report: Report, older_than_days: int) -> None:
    ec2 = session.client("ec2", region_name=region)
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=older_than_days)
    old = [s for s in paginate(ec2, "describe_snapshots", "Snapshots", OwnerIds=["self"]) if s["StartTime"] < cutoff]
    if not old:
        return
    total_gb = sum(s.get("VolumeSize", 0) for s in old)
    report.add(Finding(
        check=f"Snapshots older than {older_than_days} days",
        region=region, resource=f"{len(old)} snapshots",
        detail=f"{total_gb} GiB of source volume size, at most ~${total_gb * PRICE['snapshot_gb_month']:,.2f}/month. "
               f"Snapshots are incremental, so the real cost is lower: check it in Cost Explorer (EBS:SnapshotUsage)",
        monthly_saving_usd=0.0,
        effort="medium", risk="medium",
        fix="Agree a retention policy with the client, then use Amazon Data Lifecycle Manager to enforce it",
    ))


def nat_processed_gb(session, region, nat_id: str, days: int = 30) -> float | None:
    cw = session.client("cloudwatch", region_name=region)
    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    total = 0.0
    try:
        for metric in ("BytesInFromSource", "BytesInFromDestination"):
            resp = cw.get_metric_statistics(
                Namespace="AWS/NATGateway", MetricName=metric,
                Dimensions=[{"Name": "NatGatewayId", "Value": nat_id}],
                StartTime=start, EndTime=end, Period=86400, Statistics=["Sum"],
            )
            total += sum(p["Sum"] for p in resp.get("Datapoints", []))
    except (ClientError, BotoCoreError):
        return None
    return total / 1024 ** 3


def check_nat(session, region, report: Report) -> None:
    ec2 = session.client("ec2", region_name=region)
    nats = [n for n in paginate(ec2, "describe_nat_gateways", "NatGateways") if n.get("State") == "available"]
    if not nats:
        return
    endpoints = list(paginate(ec2, "describe_vpc_endpoints", "VpcEndpoints"))
    vpcs_with_s3_gw = {
        e["VpcId"] for e in endpoints
        if e.get("VpcEndpointType") == "Gateway" and e.get("ServiceName", "").endswith(".s3")
    }
    for nat in nats:
        nid, vpc = nat["NatGatewayId"], nat["VpcId"]
        gb = nat_processed_gb(session, region, nid)
        hourly = PRICE["nat_hour"] * HOURS_PER_MONTH
        traffic = f"{gb:,.0f} GB processed in the last 30 days (~${gb * PRICE['nat_gb']:,.0f})" if gb is not None else "traffic not available"
        if vpc not in vpcs_with_s3_gw:
            report.add(Finding(
                check="NAT gateway without S3 gateway endpoint",
                region=region, resource=label(nid, nat.get("Tags")),
                detail=f"VPC {vpc} has no free S3 gateway endpoint, so S3 traffic pays NAT processing. {traffic}. "
                       f"Saving depends on the S3 share of that traffic: confirm with VPC Flow Logs",
                monthly_saving_usd=0.0,
                effort="low", risk="low",
                fix=f"aws ec2 create-vpc-endpoint --vpc-id {vpc} --vpc-endpoint-type Gateway "
                    f"--service-name com.amazonaws.{region}.s3 --route-table-ids <private route tables> --region {region}",
            ))
        else:
            report.add(Finding(
                check="NAT gateway (review)",
                region=region, resource=label(nid, nat.get("Tags")),
                detail=f"Fixed ~${hourly:,.0f}/month. {traffic}. Check whether every AZ and environment needs its own",
                monthly_saving_usd=0.0, effort="medium", risk="medium",
                fix="Review NAT per environment; non-production VPCs can often share or drop NAT",
            ))


def check_eks(session, region, report: Report) -> None:
    eks = session.client("eks", region_name=region)
    try:
        names = list(paginate(eks, "list_clusters", "clusters"))
    except (ClientError, BotoCoreError) as exc:
        report.errors.append(f"{region} eks: {exc}")
        return
    for name in names:
        cluster = eks.describe_cluster(name=name)["cluster"]
        version = cluster.get("version", "?")
        status = None
        try:
            resp = eks.describe_cluster_versions(clusterVersions=[version])
            versions = resp.get("clusterVersions", [])
            if versions:
                status = versions[0].get("versionStatus") or versions[0].get("status")
        except (ClientError, BotoCoreError, AttributeError):
            status = None
        if status and "EXTENDED" in str(status).upper():
            report.add(Finding(
                check="EKS cluster in extended support",
                region=region, resource=name,
                detail=f"Kubernetes {version} is in extended support: $0.60/hour instead of $0.10/hour",
                monthly_saving_usd=round(PRICE["eks_extended_extra_hour"] * HOURS_PER_MONTH, 2),
                effort="high", risk="medium",
                fix="Plan the upgrade to a version in standard support (check deprecated APIs first)",
            ))
        elif status is None:
            report.add(Finding(
                check="EKS cluster (check version)",
                region=region, resource=name,
                detail=f"Kubernetes {version}; support status not returned, check it against the EKS version calendar",
                effort="low", risk="low",
            ))


def check_logs(session, region, report: Report) -> None:
    logs = session.client("logs", region_name=region)
    forever, stored = 0, 0
    try:
        for group in paginate(logs, "describe_log_groups", "logGroups"):
            if "retentionInDays" not in group:
                forever += 1
                stored += group.get("storedBytes", 0)
    except (ClientError, BotoCoreError) as exc:
        report.errors.append(f"{region} logs: {exc}")
        return
    if forever:
        gb = stored / 1024 ** 3
        report.add(Finding(
            check="Log groups kept forever",
            region=region, resource=f"{forever} log groups",
            detail=f"No retention set; {gb:,.1f} GB stored (~${gb * PRICE['logs_gb_month']:,.2f}/month today, growing every month)",
            monthly_saving_usd=0.0, effort="low", risk="low",
            fix="aws logs put-retention-policy --log-group-name <name> --retention-in-days 30",
        ))


def check_instances(session, region, report: Report) -> None:
    ec2 = session.client("ec2", region_name=region)
    counts: dict[str, int] = {}
    for res in paginate(ec2, "describe_instances", "Reservations",
                        Filters=[{"Name": "instance-state-name", "Values": ["running"]}]):
        for inst in res["Instances"]:
            family = inst["InstanceType"].split(".")[0]
            if family in OLD_X86_FAMILIES:
                counts[inst["InstanceType"]] = counts.get(inst["InstanceType"], 0) + 1
    if counts:
        listed = ", ".join(f"{n}x {t}" for t, n in sorted(counts.items()))
        report.add(Finding(
            check="Graviton / newer generation candidates",
            region=region, resource=f"{sum(counts.values())} running instances",
            detail=f"{listed}. Graviton gives up to 40% better price performance; check that images support ARM",
            monthly_saving_usd=0.0, effort="medium", risk="medium",
            fix="Check rightsizing in Compute Optimizer, then test the workload on the Graviton equivalent",
        ))


# ---------------------------------------------------------------- output

def render_markdown(report: Report) -> str:
    today = dt.date.today().isoformat()
    lines = [
        "# FoldNine AWS quick cost scan",
        "",
        f"Account: {report.account or 'unknown'} · Regions: {', '.join(report.regions)} · Date: {today}",
        "",
        f"**Estimated savings found: ${report.total:,.2f} per month (${report.total * 12:,.0f} per year).**",
        "",
        "Only findings with a reliable estimate are counted in the total. "
        "Prices are us-east-1 list prices; confirm against your bill.",
        "",
        "## Summary by check",
        "",
        "| Check | Findings | Est. saving / month |",
        "| --- | ---: | ---: |",
    ]
    by_check: dict[str, list[Finding]] = {}
    for f in report.findings:
        by_check.setdefault(f.check, []).append(f)
    for check, items in sorted(by_check.items(), key=lambda kv: -sum(f.monthly_saving_usd for f in kv[1])):
        lines.append(f"| {check} | {len(items)} | ${sum(f.monthly_saving_usd for f in items):,.2f} |")
    lines += ["", "## All findings", "",
              "| Region | Check | Resource | Detail | Saving / month | Effort | Risk |",
              "| --- | --- | --- | --- | ---: | --- | --- |"]
    for f in sorted(report.findings, key=lambda x: -x.monthly_saving_usd):
        saving = f"${f.monthly_saving_usd:,.2f}" if f.monthly_saving_usd else "review"
        detail = f.detail.replace("|", "/")
        lines.append(f"| {f.region} | {f.check} | {f.resource} | {detail} | {saving} | {f.effort} | {f.risk} |")
    fixes = [f for f in report.findings if f.fix]
    if fixes:
        lines += ["", "## How to fix", ""]
        for f in fixes:
            lines += [f"**{f.check} – {f.resource} ({f.region})**", "", "```", f.fix, "```", ""]
    if report.errors:
        lines += ["", "## Not checked", ""] + [f"- {e}" for e in report.errors]
    lines += ["", "---", "Read-only scan by FoldNine · foldnine.dev · uros@foldnine.dev", ""]
    return "\n".join(lines)


CHECKS = [check_ebs, check_eips, check_nat, check_eks, check_logs, check_instances]


def run(session, regions: list[str], snapshot_days: int = 90) -> Report:
    report = Report(regions=regions)
    try:
        report.account = session.client("sts").get_caller_identity()["Account"]
    except (ClientError, BotoCoreError):
        pass
    for region in regions:
        for check in CHECKS:
            try:
                check(session, region, report)
            except (ClientError, BotoCoreError) as exc:
                report.errors.append(f"{region} {check.__name__}: {exc}")
        try:
            check_snapshots(session, region, report, snapshot_days)
        except (ClientError, BotoCoreError) as exc:
            report.errors.append(f"{region} check_snapshots: {exc}")
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="FoldNine read-only AWS quick cost scan")
    p.add_argument("--profile")
    p.add_argument("--role-arn")
    p.add_argument("--external-id")
    p.add_argument("--regions", nargs="*", help="Default: all enabled regions")
    p.add_argument("--snapshot-days", type=int, default=90)
    p.add_argument("--output", default="foldnine-scan-report.md")
    p.add_argument("--json", dest="json_out", help="Also write findings as JSON to this file")
    args = p.parse_args(argv)

    session = make_session(args.profile, args.role_arn, args.external_id)
    regions = args.regions or enabled_regions(session)
    report = run(session, regions, args.snapshot_days)

    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(report))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump({"account": report.account, "total_monthly_usd": report.total,
                       "findings": [asdict(f) for f in report.findings], "errors": report.errors}, fh, indent=2)
    print(f"{len(report.findings)} findings, ~${report.total:,.2f}/month. Report: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
