variable "activation" {
  description = "Leave null until private image, credentials, migration and independent review are complete."
  type        = object({ profile = string, digest = string, schema = string })
  default     = null
}
module "network" {
  source = "./modules/network"
  name   = local.name
  cidr   = local.cidr
  region = local.region
}
module "storage" {
  source          = "./modules/storage"
  name            = local.name
  db_group        = module.network.database
  subnets         = module.network.subnets
  snapshot_suffix = substr(var.digest, 7, 12)
}
resource "aws_ecr_repository" "release" {
  name                 = local.name
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  image_scanning_configuration { scan_on_push = true }
}
resource "aws_ecs_cluster" "app" { name = local.name }
locals {
  commands = {
    api     = "api"
    worker  = local.alder ? "retention" : "worker"
    migrate = "migrate"
  }
  services = toset(["api", "worker"])
  image    = "${var.account}.dkr.ecr.${local.region}.amazonaws.com/${local.name}@${var.digest}"
  trust = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Action = "sts:AssumeRole", Principal = { Service = "ecs-tasks.amazonaws.com" },
    Condition = { StringEquals = { "aws:SourceAccount" = var.account }, ArnLike = { "aws:SourceArn" = "arn:aws:ecs:${local.region}:${var.account}:*" } }
  }] })
}
resource "aws_cloudwatch_log_group" "component" {
  for_each          = local.commands
  name              = "/deploybridge/${var.profile}/${each.key}"
  retention_in_days = 7
}
resource "aws_secretsmanager_secret" "password" {
  for_each                = local.commands
  name                    = "${local.name}/${each.key}/password"
  recovery_window_in_days = 7
}
resource "aws_iam_role" "execution" {
  for_each           = local.commands
  name               = "${local.name}-${each.key}-execution"
  assume_role_policy = local.trust
}
resource "aws_iam_role" "task" {
  for_each           = local.commands
  name               = "${local.name}-${each.key}-task"
  assume_role_policy = local.trust
}
# No AWS application permissions until a storage consumer is approved.
resource "aws_iam_role_policy" "execution" {
  for_each = local.commands
  role     = aws_iam_role.execution[each.key].id
  name     = "startup"
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
    { Effect = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"], Resource = aws_ecr_repository.release.arn },
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.component[each.key].arn}:*" },
    { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = aws_secretsmanager_secret.password[each.key].arn }
  ] })
}
resource "aws_ecs_task_definition" "app" {
  for_each                 = local.commands
  family                   = "${local.name}-${each.key}"
  cpu                      = "256"
  memory                   = "512"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  execution_role_arn       = aws_iam_role.execution[each.key].arn
  task_role_arn            = aws_iam_role.task[each.key].arn
  skip_destroy             = true
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name            = each.key, image = local.image, essential = true, command = [each.value],
    user            = "10001:10001", readonlyRootFilesystem = true, privileged = false,
    linuxParameters = { capabilities = { drop = ["ALL"] } },
    environment = [
      { name = "PROFILE", value = var.profile },
      { name = "DB_HOST", value = module.storage.hostname }
    ],
    secrets     = [{ name = "DB_PASSWORD", valueFrom = aws_secretsmanager_secret.password[each.key].arn }],
    healthCheck = each.key == "api" ? { command = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=3)"], interval = 30, timeout = 5, retries = 3, startPeriod = 30 } : null,
    logConfiguration = { logDriver = "awslogs", options = {
      awslogs-group  = aws_cloudwatch_log_group.component[each.key].name,
      awslogs-region = local.region, awslogs-stream-prefix = "task"
    } }
  }])
}
resource "aws_ecs_service" "app" {
  for_each               = local.services
  name                   = each.key
  cluster                = aws_ecs_cluster.app.id
  task_definition        = aws_ecs_task_definition.app[each.key].arn
  launch_type            = "FARGATE"
  platform_version       = "1.4.0"
  desired_count          = var.activation == null ? 0 : 1
  wait_for_steady_state  = true
  enable_execute_command = false
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    assign_public_ip = false
    subnets          = module.network.subnets
    security_groups  = [module.network.tasks]
  }
  lifecycle {
    precondition {
      condition     = var.activation == null ? true : (var.activation.profile == var.profile && var.activation.digest == var.digest && var.activation.schema == "0010")
      error_message = "Activation must attest this profile, image and migrated schema."
    }
  }
  depends_on = [aws_iam_role_policy.execution, module.network]
}
output "inventory" {
  value = { region = local.region, profile = var.profile, cluster = aws_ecs_cluster.app.name, archive = module.storage.archive,
  migration = aws_ecs_task_definition.app["migrate"].arn, subnets = module.network.subnets, task_group = module.network.tasks, image = local.image }
}
