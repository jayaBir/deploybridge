terraform {
  required_version = "= 1.12.2"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.28.0"
    }
  }
}

variable "profile" {
  type = string
  validation {
    condition     = contains(["meadowline", "alder"], var.profile)
    error_message = "Select meadowline or alder."
  }
}
variable "account" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account))
    error_message = "Expected an approved AWS account number."
  }
}
variable "digest" {
  type = string
  validation {
    condition     = can(regex("^sha256:[0-9a-f]{64}$", var.digest))
    error_message = "An immutable Linux AMD64 digest is required."
  }
}

locals {
  alder  = var.profile == "alder"
  region = local.alder ? "eu-west-1" : "us-east-1"
  name   = "db6-${var.profile}"
  cidr   = local.alder ? "10.62.0.0/20" : "10.61.0.0/20"
}
provider "aws" {
  region              = local.region
  allowed_account_ids = [var.account]
  default_tags {
    tags = { Project = "DeployBridge", Profile = var.profile, Phase = "6" }
  }
}
