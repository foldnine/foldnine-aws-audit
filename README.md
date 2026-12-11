# FoldNine AWS Cost Audit toolkit

A read-only AWS cost scan for startups and small SaaS teams, plus the IAM role
that lets an outside auditor run it safely.

- **Read-only.** Nothing in your account is changed, created or deleted.
- **No passwords or access keys shared.** You create a role that only the auditor's
  account can assume, and only with an External ID that you both know.
- **Every finding has a dollar estimate and the exact command to fix it.**

[See a sample report](sample-report.md) (simulated data).

## What it checks

| Check | Why it costs money |
| --- | --- |
| gp2 volumes that can move to gp3 | gp3 is 20% cheaper per GB, and the switch needs no downtime |
| Unattached EBS volumes | You pay for disks no instance uses |
| Unused Elastic IPs | Every public IPv4 address costs $0.005 per hour |
| NAT gateways without an S3 gateway endpoint | S3 traffic pays NAT processing; the gateway endpoint is free |
| EKS clusters in extended support | $0.60 per cluster-hour instead of $0.10 |
| Old EBS snapshots | Backups nobody cleans up keep growing |
| Log groups with no retention | CloudWatch keeps logs forever by default |
| Older x86 instance families | Graviton gives up to 40% better price performance |

Prices are us-east-1 list prices and are estimates. A full audit also covers Savings
Plans coverage, rightsizing, data transfer and architecture, which need a human look.

## 1. Give read-only access (client side)

**Terraform**

```bash
cd terraform
terraform init
terraform apply \
  -var auditor_account_id=<AUDITOR_ACCOUNT_ID> \
  -var external_id=<SHARED_EXTERNAL_ID>
# send the role_arn output to the auditor
```

**CloudFormation:** create a stack from `cloudformation/audit-role.yaml` in the console
and fill in the two parameters.

The role gets the AWS managed policies `ViewOnlyAccess` and `AWSBillingReadOnlyAccess`,
plus read access to Cost Explorer, Cost Optimization Hub, Compute Optimizer, CloudWatch
metrics and EKS/RDS versions. When the audit is finished, run `terraform destroy` or
delete the stack.

## 2. Run the scan (auditor side)

```bash
pip install boto3
python scanner/foldnine_scan.py \
  --role-arn arn:aws:iam::<CLIENT_ACCOUNT_ID>:role/FoldNineCostAuditReadOnly \
  --external-id <SHARED_EXTERNAL_ID> \
  --output report.md --json report.json
```

You can also scan your own account with `--profile <name>`. Without `--regions` it
scans every enabled region.

## Tests

```bash
pip install boto3 "moto[ec2,eks,rds,s3]" pytest
pytest -q tests
```

The tests run against a simulated AWS account (moto); no real account is touched.

## Want the full audit?

Fixed-price AWS cost audits with a prioritised report and a walkthrough call:
[foldnine.dev](https://foldnine.dev) · uros@foldnine.dev

## License

MIT
