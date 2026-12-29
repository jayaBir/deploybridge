mock_provider "aws" {}
variables {
  profile = "meadowline"
  account = "123456789012"
  digest  = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}
run "shared" {
  command = plan
  assert {
    condition     = local.region == "us-east-1" && local.commands.worker == "worker" && module.storage.protected
    error_message = "Shared profile storage or worker changed."
  }
  assert {
    condition     = module.network.endpoint_count == 4 && !anytrue(module.network.public_ips) && length(aws_ecs_service.app) == 2 && alltrue([for service in aws_ecs_service.app : service.desired_count == 0 && !service.network_configuration[0].assign_public_ip && !service.enable_execute_command && service.deployment_circuit_breaker[0].rollback])
    error_message = "Private bootstrap boundary violated."
  }
  assert {
    condition     = length(aws_iam_role.execution) == 3 && length(aws_secretsmanager_secret.password) == 3 && aws_ecr_repository.release.image_tag_mutability == "IMMUTABLE" && endswith(local.image, var.digest)
    error_message = "Release or identity contract changed."
  }
}
run "dedicated" {
  command = plan
  variables { profile = "alder" }
  assert {
    condition     = local.region == "eu-west-1" && local.commands.worker == "retention" && module.storage.protected && local.cidr == "10.62.0.0/20" && !anytrue(module.network.public_ips)
    error_message = "Alder must use the dedicated regional configuration."
  }
}
run "tag_rejected" {
  command = plan
  variables { digest = "latest" }
  expect_failures = [var.digest]
}
run "wrong_profile" {
  command = plan
  variables { profile = "foreign" }
  expect_failures = [var.profile]
}
run "wrong_activation" {
  command = plan
  variables { activation = { profile = "alder", digest = "wrong", schema = "0009" } }
  expect_failures = [aws_ecs_service.app]
}
