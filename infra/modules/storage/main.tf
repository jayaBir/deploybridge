variable "name" { type = string }
variable "db_group" { type = string }
variable "subnets" { type = list(string) }
variable "snapshot_suffix" { type = string }

resource "aws_db_subnet_group" "private" {
  name       = var.name
  subnet_ids = var.subnets
}
resource "aws_db_parameter_group" "postgres" {
  name   = var.name
  family = "postgres16"
  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }
}
resource "aws_db_instance" "postgres" {
  identifier                  = var.name
  engine                      = "postgres"
  engine_version              = "16"
  auto_minor_version_upgrade  = true
  allow_major_version_upgrade = false
  instance_class              = "db.t4g.micro"
  allocated_storage           = 20
  storage_type                = "gp3"
  storage_encrypted           = true
  multi_az                    = false
  publicly_accessible         = false
  db_name                     = "bridge"
  username                    = "bridge_owner"
  manage_master_user_password = true
  db_subnet_group_name        = aws_db_subnet_group.private.name
  parameter_group_name        = aws_db_parameter_group.postgres.name
  vpc_security_group_ids      = [var.db_group]
  backup_retention_period     = 7
  backup_window               = "02:00-02:30"
  maintenance_window          = "sun:04:00-sun:04:30"
  copy_tags_to_snapshot       = true
  deletion_protection         = true
  skip_final_snapshot         = false
  final_snapshot_identifier   = "${var.name}-final-${var.snapshot_suffix}"
  lifecycle { prevent_destroy = true }
}
resource "aws_s3_bucket" "archive" {
  bucket_prefix = "${var.name}-"
  force_destroy = false
}
resource "aws_s3_bucket_public_access_block" "archive" {
  bucket                  = aws_s3_bucket.archive.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_server_side_encryption_configuration" "archive" {
  bucket = aws_s3_bucket.archive.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}
resource "aws_s3_bucket_versioning" "archive" {
  bucket = aws_s3_bucket.archive.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_policy" "tls" {
  bucket     = aws_s3_bucket.archive.id
  depends_on = [aws_s3_bucket_public_access_block.archive]
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Deny", Principal = "*", Action = "s3:*", Resource = [aws_s3_bucket.archive.arn, "${aws_s3_bucket.archive.arn}/*"],
    Condition = { Bool = { "aws:SecureTransport" = "false" } }
  }] })
}
output "hostname" { value = aws_db_instance.postgres.address }
output "archive" { value = aws_s3_bucket.archive.arn }
output "protected" { value = aws_db_instance.postgres.storage_encrypted && !aws_db_instance.postgres.publicly_accessible && aws_db_instance.postgres.deletion_protection && aws_db_instance.postgres.backup_retention_period == 7 && aws_s3_bucket_public_access_block.archive.block_public_policy }
