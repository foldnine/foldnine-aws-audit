output "role_arn" {
  description = "Send this ARN to the auditor. Together with the External ID it is all they need."
  value       = aws_iam_role.audit.arn
}
