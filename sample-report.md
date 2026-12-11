# FoldNine AWS quick cost scan

Account: 123456789012 (demo, simulated data) · Regions: eu-central-1 · Date: 2026-12-10

**Estimated savings found: $215.43 per month ($2,585 per year).**

Only findings with a reliable estimate are counted in the total. Prices are us-east-1 list prices; confirm against your bill.

## Summary by check

| Check | Findings | Est. saving / month |
| --- | ---: | ---: |
| Unattached EBS volume | 5 | $204.00 |
| Unused Elastic IP | 3 | $10.95 |
| gp2 volume can move to gp3 | 3 | $0.48 |
| NAT gateway without S3 gateway endpoint | 1 | $0.00 |
| Log groups kept forever | 1 | $0.00 |
| Graviton / newer generation candidates | 1 | $0.00 |

## All findings

| Region | Check | Resource | Detail | Saving / month | Effort | Risk |
| --- | --- | --- | --- | ---: | --- | --- |
| eu-central-1 | Unattached EBS volume | vol-39ad298d0b2d08b8d | 1000 GiB gp2, not attached to any instance | $100.00 | low | medium |
| eu-central-1 | Unattached EBS volume | vol-49c1014cb08f2c2c3 | 500 GiB gp2, not attached to any instance | $50.00 | low | medium |
| eu-central-1 | Unattached EBS volume | vol-568e3703ff9a58804 | 300 GiB gp3, not attached to any instance | $24.00 | low | medium |
| eu-central-1 | Unattached EBS volume | vol-b43db1827e399e26f | 200 GiB gp2, not attached to any instance | $20.00 | low | medium |
| eu-central-1 | Unattached EBS volume | vol-4a20176850f4573ad | 100 GiB gp2, not attached to any instance | $10.00 | low | medium |
| eu-central-1 | Unused Elastic IP | 127.165.183.196 (eipalloc-df82f819665710d39) | Allocated but not associated with any resource | $3.65 | low | low |
| eu-central-1 | Unused Elastic IP | 127.41.92.17 (eipalloc-f0a2ec6a4077b218b) | Allocated but not associated with any resource | $3.65 | low | low |
| eu-central-1 | Unused Elastic IP | 127.26.46.93 (eipalloc-85a3207efe680913f) | Allocated but not associated with any resource | $3.65 | low | low |
| eu-central-1 | gp2 volume can move to gp3 | vol-3c0e6c5c39cd38e9a | 8 GiB gp2 | $0.16 | low | low |
| eu-central-1 | gp2 volume can move to gp3 | vol-48da0359f0c4a9241 | 8 GiB gp2 | $0.16 | low | low |
| eu-central-1 | gp2 volume can move to gp3 | vol-38ff317424b54b3cd | 8 GiB gp2 | $0.16 | low | low |
| eu-central-1 | NAT gateway without S3 gateway endpoint | nat-db3965754a6b35f7d | VPC vpc-b008700f84d928270 has no free S3 gateway endpoint, so S3 traffic pays NAT processing. 0 GB processed in the last 30 days (~$0). Saving depends on the S3 share of that traffic: confirm with VPC Flow Logs | review | low | low |
| eu-central-1 | Log groups kept forever | 3 log groups | No retention set; 0.0 GB stored (~$0.00/month today, growing every month) | review | low | low |
| eu-central-1 | Graviton / newer generation candidates | 3 running instances | 2x m5.xlarge, 1x t3.medium. Graviton gives up to 40% better price performance; check that images support ARM | review | medium | medium |

## How to fix

**gp2 volume can move to gp3 – vol-3c0e6c5c39cd38e9a (eu-central-1)**

```
aws ec2 modify-volume --volume-id vol-3c0e6c5c39cd38e9a --volume-type gp3 --region eu-central-1
```

**gp2 volume can move to gp3 – vol-48da0359f0c4a9241 (eu-central-1)**

```
aws ec2 modify-volume --volume-id vol-48da0359f0c4a9241 --volume-type gp3 --region eu-central-1
```

**gp2 volume can move to gp3 – vol-38ff317424b54b3cd (eu-central-1)**

```
aws ec2 modify-volume --volume-id vol-38ff317424b54b3cd --volume-type gp3 --region eu-central-1
```

**Unattached EBS volume – vol-49c1014cb08f2c2c3 (eu-central-1)**

```
aws ec2 create-snapshot --volume-id vol-49c1014cb08f2c2c3 --region eu-central-1  # then: aws ec2 delete-volume --volume-id vol-49c1014cb08f2c2c3 --region eu-central-1
```

**Unattached EBS volume – vol-b43db1827e399e26f (eu-central-1)**

```
aws ec2 create-snapshot --volume-id vol-b43db1827e399e26f --region eu-central-1  # then: aws ec2 delete-volume --volume-id vol-b43db1827e399e26f --region eu-central-1
```

**Unattached EBS volume – vol-4a20176850f4573ad (eu-central-1)**

```
aws ec2 create-snapshot --volume-id vol-4a20176850f4573ad --region eu-central-1  # then: aws ec2 delete-volume --volume-id vol-4a20176850f4573ad --region eu-central-1
```

**Unattached EBS volume – vol-39ad298d0b2d08b8d (eu-central-1)**

```
aws ec2 create-snapshot --volume-id vol-39ad298d0b2d08b8d --region eu-central-1  # then: aws ec2 delete-volume --volume-id vol-39ad298d0b2d08b8d --region eu-central-1
```

**Unattached EBS volume – vol-568e3703ff9a58804 (eu-central-1)**

```
aws ec2 create-snapshot --volume-id vol-568e3703ff9a58804 --region eu-central-1  # then: aws ec2 delete-volume --volume-id vol-568e3703ff9a58804 --region eu-central-1
```

**Unused Elastic IP – 127.165.183.196 (eipalloc-df82f819665710d39) (eu-central-1)**

```
aws ec2 release-address --allocation-id eipalloc-df82f819665710d39 --region eu-central-1
```

**Unused Elastic IP – 127.41.92.17 (eipalloc-f0a2ec6a4077b218b) (eu-central-1)**

```
aws ec2 release-address --allocation-id eipalloc-f0a2ec6a4077b218b --region eu-central-1
```

**Unused Elastic IP – 127.26.46.93 (eipalloc-85a3207efe680913f) (eu-central-1)**

```
aws ec2 release-address --allocation-id eipalloc-85a3207efe680913f --region eu-central-1
```

**NAT gateway without S3 gateway endpoint – nat-db3965754a6b35f7d (eu-central-1)**

```
aws ec2 create-vpc-endpoint --vpc-id vpc-b008700f84d928270 --vpc-endpoint-type Gateway --service-name com.amazonaws.eu-central-1.s3 --route-table-ids <private route tables> --region eu-central-1
```

**Log groups kept forever – 3 log groups (eu-central-1)**

```
aws logs put-retention-policy --log-group-name <name> --retention-in-days 30
```

**Graviton / newer generation candidates – 3 running instances (eu-central-1)**

```
Check rightsizing in Compute Optimizer, then test the workload on the Graviton equivalent
```


---
Read-only scan by FoldNine · foldnine.dev · uros@foldnine.dev
