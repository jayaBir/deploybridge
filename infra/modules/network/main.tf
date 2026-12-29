variable "name" { type = string }
variable "region" { type = string }
variable "cidr" { type = string }

resource "aws_vpc" "private" {
  cidr_block           = var.cidr
  enable_dns_hostnames = true
  enable_dns_support   = true
}
resource "aws_subnet" "private" {
  count                   = 2
  vpc_id                  = aws_vpc.private.id
  availability_zone       = "${var.region}${count.index == 0 ? "a" : "b"}"
  cidr_block              = cidrsubnet(var.cidr, 4, count.index)
  map_public_ip_on_launch = false
}
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.private.id
}
resource "aws_route_table_association" "private" {
  count          = 2
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}
resource "aws_security_group" "boundary" {
  for_each = toset(["tasks", "database", "endpoints"])
  vpc_id   = aws_vpc.private.id
  name     = "${var.name}-${each.key}"
}
locals { ports = { database = 5432, endpoints = 443 } }
resource "aws_vpc_security_group_ingress_rule" "from_tasks" {
  for_each                     = local.ports
  security_group_id            = aws_security_group.boundary[each.key].id
  referenced_security_group_id = aws_security_group.boundary["tasks"].id
  from_port                    = each.value
  to_port                      = each.value
  ip_protocol                  = "tcp"
}
resource "aws_vpc_security_group_egress_rule" "tasks" {
  for_each                     = local.ports
  security_group_id            = aws_security_group.boundary["tasks"].id
  referenced_security_group_id = aws_security_group.boundary[each.key].id
  from_port                    = each.value
  to_port                      = each.value
  ip_protocol                  = "tcp"
}
resource "aws_vpc_endpoint" "interface" {
  for_each            = toset(["ecr.api", "ecr.dkr", "logs", "secretsmanager"])
  vpc_id              = aws_vpc.private.id
  vpc_endpoint_type   = "Interface"
  service_name        = "com.amazonaws.${var.region}.${each.key}"
  private_dns_enabled = true
  subnet_ids          = aws_subnet.private[*].id
  security_group_ids  = [aws_security_group.boundary["endpoints"].id]
}
resource "aws_vpc_endpoint" "s3" {
  vpc_id          = aws_vpc.private.id
  service_name    = "com.amazonaws.${var.region}.s3"
  route_table_ids = [aws_route_table.private.id]
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Principal = "*", Action = ["s3:GetObject"], Resource = ["arn:aws:s3:::prod-${var.region}-starport-layer-bucket/*"] },
    { Effect = "Allow", Principal = "*", Action = ["s3:GetObject", "s3:PutObject"], Resource = ["arn:aws:s3:::${var.name}-*/archive/*"] }
  ] })
}
resource "aws_vpc_security_group_egress_rule" "layers" {
  security_group_id = aws_security_group.boundary["tasks"].id
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
}
output "tasks" { value = aws_security_group.boundary["tasks"].id }
output "database" { value = aws_security_group.boundary["database"].id }
output "subnets" { value = aws_subnet.private[*].id }
output "endpoint_count" { value = length(aws_vpc_endpoint.interface) }
output "public_ips" { value = aws_subnet.private[*].map_public_ip_on_launch }
