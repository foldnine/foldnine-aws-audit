# FoldNine AWS Cost Audit - read-only role
#
# The client applies this in their own AWS account. It creates one IAM role
# that the auditor's AWS account can assume, only with the agreed External ID.
# The role can read configuration, billing and cost recommendations.
# It cannot change, create or delete anything.
#
# When the audit is finished: terraform destroy

terraform {
  required_version = ">= 1.3"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
  }
}

data "aws_iam_policy_document" "trust" {
  statement {
    sid     = "AllowAuditorAssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.auditor_account_id}:root"]
    }

    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = [var.external_id]
    }
  }
}

resource "aws_iam_role" "audit" {
  name                 = var.role_name
  description          = "Read-only access for a FoldNine AWS cost audit. Delete when the audit is finished."
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  max_session_duration = 3600
  tags                 = var.tags
}

# AWS managed: read-only view of resource configuration (no data inside S3, DynamoDB etc.)
resource "aws_iam_role_policy_attachment" "view_only" {
  role       = aws_iam_role.audit.name
  policy_arn = "arn:aws:iam::aws:policy/job-function/ViewOnlyAccess"
}

# AWS managed: read-only access to Billing and Cost Management
resource "aws_iam_role_policy_attachment" "billing_read" {
  role       = aws_iam_role.audit.name
  policy_arn = "arn:aws:iam::aws:policy/AWSBillingReadOnlyAccess"
}

# Extra read-only permissions the audit needs that the managed policies may not cover
data "aws_iam_policy_document" "cost_read" {
  statement {
    sid    = "CostRecommendationsRead"
    effect = "Allow"
    actions = [
      "ce:Get*",
      "ce:Describe*",
      "ce:List*",
      "cost-optimization-hub:Get*",
      "cost-optimization-hub:List*",
      "compute-optimizer:Get*",
      "compute-optimizer:Describe*",
      "savingsplans:Describe*",
      "pricing:GetProducts",
      "pricing:DescribeServices",
    ]
    resources = ["*"]
  }

  statement {
    sid    = "MetricsAndVersionsRead"
    effect = "Allow"
    actions = [
      "cloudwatch:GetMetricData",
      "cloudwatch:GetMetricStatistics",
      "cloudwatch:ListMetrics",
      "eks:DescribeCluster",
      "eks:DescribeClusterVersions",
      "eks:ListClusters",
      "rds:DescribeDBInstances",
      "rds:DescribeDBClusters",
      "rds:DescribeDBEngineVersions",
      "logs:DescribeLogGroups",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "cost_read" {
  name   = "foldnine-cost-read"
  role   = aws_iam_role.audit.id
  policy = data.aws_iam_policy_document.cost_read.json
}
