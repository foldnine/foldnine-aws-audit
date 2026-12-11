variable "auditor_account_id" {
  description = "AWS account ID of the auditor (FoldNine). 12 digits."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.auditor_account_id))
    error_message = "auditor_account_id must be a 12-digit AWS account ID."
  }
}

variable "external_id" {
  description = "Secret shared only between you and the auditor, for example the invoice number plus a random suffix."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.external_id) >= 12
    error_message = "external_id must be at least 12 characters."
  }
}

variable "role_name" {
  description = "Name of the audit role."
  type        = string
  default     = "FoldNineCostAuditReadOnly"
}

variable "tags" {
  description = "Tags added to the role."
  type        = map(string)
  default = {
    Purpose   = "cost-audit"
    Auditor   = "FoldNine"
    DeleteBy  = "end-of-audit"
    ManagedBy = "terraform"
  }
}
