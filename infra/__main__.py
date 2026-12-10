"""FraudGuard — infraestructura como código (Pulumi + AWS).

Componentes:
  * S3 (versionado + cifrado)      -> data lake, registro de modelos, reportes de drift
  * ECR + build Docker              -> una imagen para API, entrenamiento y monitoreo
  * ECS Fargate + ALB (2 AZ)        -> API de scoring, autoescalado 2..6 tareas
  * DynamoDB on-demand + TTL + PITR -> log de predicciones (auditoría y monitoreo)
  * SNS                             -> alertas de fraude y de drift
  * EventBridge Scheduler           -> reentrenamiento semanal y monitoreo diario (tareas Fargate)
  * CloudWatch                      -> logs, métricas de negocio, alarmas y dashboard
"""
import json
import os
from pathlib import Path

import pulumi
import pulumi_aws as aws
import pulumi_docker as docker

cfg = pulumi.Config()
project = pulumi.get_project()
stack = pulumi.get_stack()
name = f"{project}-{stack}"
alert_email = cfg.get("alertEmail")
desired = cfg.get_int("desiredCount") or 2
max_tasks = cfg.get_int("maxCount") or 6
region = aws.get_region().region
account = aws.get_caller_identity().account_id
METRICS_NS = "FraudGuard"
# Contrato entre los dos proyectos del repo: la infra sólo conoce el DIRECTORIO de la app
# (su Dockerfile, data/ y models/ para el bootstrap), nunca importa su código. Configurable
# con `pulumi config set appDir <ruta>` por si la app vive en otro repo.
ROOT = Path(cfg.get("appDir") or Path(__file__).resolve().parent.parent / "proyect").resolve()
tags = {"Project": "FraudGuard", "Course": "Univalle-MLOps", "ManagedBy": "Pulumi"}

# --------------------------------------------------------------------------- S3
bucket = aws.s3.Bucket("ml-bucket", bucket_prefix=f"{name}-", force_destroy=True, tags=tags)
aws.s3.BucketVersioning("ml-bucket-versioning", bucket=bucket.id,
                        versioning_configuration={"status": "Enabled"})
aws.s3.BucketServerSideEncryptionConfiguration(
    "ml-bucket-sse", bucket=bucket.id,
    rules=[{"apply_server_side_encryption_by_default": {"sse_algorithm": "AES256"}}])
aws.s3.BucketPublicAccessBlock("ml-bucket-pab", bucket=bucket.id, block_public_acls=True,
                               block_public_policy=True, ignore_public_acls=True,
                               restrict_public_buckets=True)
aws.s3.BucketLifecycleConfiguration(
    "ml-bucket-lifecycle", bucket=bucket.id,
    rules=[{"id": "expire-reports", "status": "Enabled", "filter": {"prefix": "reports/"},
            "expiration": {"days": 90}},
           {"id": "old-versions", "status": "Enabled", "filter": {},
            "noncurrent_version_expiration": {"noncurrent_days": 30}}])

# Datos y modelo inicial (bootstrap). El reentrenamiento programado escribe nuevas
# versiones directamente en S3; Pulumi no las sobrescribe (ignore_changes: sólo se suben al crear).
# La ruta del asset es RELATIVA a este proyecto (Pulumi corre el programa desde infra/): el estado
# guarda esa ruta, y con ignore_changes Pulumi vuelve a abrir el asset VIEJO en cada `up`. Con una
# ruta absoluta, el estado quedaba atado a la máquina que desplegó (incidente: un estado creado en
# CloudShell pedía /home/cloudshell-user/... al desplegar desde otra máquina).
INFRA_DIR = Path(__file__).resolve().parent
seed_files = [(f.relative_to(ROOT).as_posix(), os.path.relpath(f, INFRA_DIR))
              for f in sorted((ROOT / "data").glob("*.csv")) + sorted((ROOT / "models").rglob("*"))
              if f.is_file()]
seed_objects = [
    aws.s3.BucketObjectv2(
        f"seed-{key.replace('/', '-')}", bucket=bucket.id, key=key,
        source=pulumi.FileAsset(ruta),
        opts=pulumi.ResourceOptions(ignore_changes=["source", "etag"]))
    for key, ruta in seed_files]

# --------------------------------------------------------------------- DynamoDB
table = aws.dynamodb.Table(
    "predictions", billing_mode="PAY_PER_REQUEST", hash_key="transaction_id",
    attributes=[{"name": "transaction_id", "type": "S"}],
    ttl={"attribute_name": "expires_at", "enabled": True},
    point_in_time_recovery={"enabled": True}, tags=tags)

# -------------------------------------------------------------------------- SNS
topic = aws.sns.Topic("fraud-alerts", name=f"{name}-alerts", tags=tags)
if alert_email:
    aws.sns.TopicSubscription("alert-email", topic=topic.arn, protocol="email",
                              endpoint=alert_email)

# ------------------------------------------------------------------- ECR+Docker
repo = aws.ecr.Repository("api-repo", name=f"{name}", force_delete=True,
                          image_scanning_configuration={"scan_on_push": True}, tags=tags)
aws.ecr.LifecyclePolicy("api-repo-lifecycle", repository=repo.name, policy=json.dumps({
    "rules": [{"rulePriority": 1, "description": "Conservar 10 imágenes",
               "selection": {"tagStatus": "any", "countType": "imageCountMoreThan",
                             "countNumber": 10}, "action": {"type": "expire"}}]}))
auth = aws.ecr.get_authorization_token_output(registry_id=repo.registry_id)
image = docker.Image(
    "api-image",
    build=docker.DockerBuildArgs(context=str(ROOT), dockerfile=str(ROOT / "Dockerfile"),
                                 platform="linux/amd64"),
    image_name=repo.repository_url.apply(lambda u: f"{u}:latest"),
    registry=docker.RegistryArgs(server=repo.repository_url, username=auth.user_name,
                                 password=pulumi.Output.secret(auth.password)))
image_ref = image.repo_digest  # despliegue inmutable: cada build nuevo = nueva revisión

# -------------------------------------------------------------------------- IAM
assume_ecs = json.dumps({"Version": "2012-10-17", "Statement": [{
    "Effect": "Allow", "Principal": {"Service": "ecs-tasks.amazonaws.com"},
    "Action": "sts:AssumeRole"}]})
exec_role = aws.iam.Role("task-exec-role", assume_role_policy=assume_ecs, tags=tags)
aws.iam.RolePolicyAttachment(
    "task-exec-policy", role=exec_role.name,
    policy_arn="arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy")

task_role = aws.iam.Role("task-role", assume_role_policy=assume_ecs, tags=tags)
aws.iam.RolePolicy("task-role-policy", role=task_role.id, policy=pulumi.Output.all(
    bucket.arn, table.arn, topic.arn).apply(lambda a: json.dumps({
        "Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"],
             "Resource": f"{a[0]}/*"},
            {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": a[0]},
            {"Effect": "Allow", "Action": ["dynamodb:PutItem", "dynamodb:BatchWriteItem",
                                           "dynamodb:Scan", "dynamodb:GetItem"],
             "Resource": a[1]},
            {"Effect": "Allow", "Action": "sns:Publish", "Resource": a[2]},
            {"Effect": "Allow", "Action": "cloudwatch:PutMetricData", "Resource": "*",
             "Condition": {"StringEquals": {"cloudwatch:namespace": METRICS_NS}}}]})))

# ---------------------------------------------------------------------- Network
vpc = aws.ec2.get_vpc(default=True)
subnets = aws.ec2.get_subnets(filters=[{"name": "vpc-id", "values": [vpc.id]},
                                       {"name": "default-for-az", "values": ["true"]}])
alb_sg = aws.ec2.SecurityGroup(
    "alb-sg", vpc_id=vpc.id, description="FraudGuard ALB - HTTP publico",
    ingress=[{"protocol": "tcp", "from_port": 80, "to_port": 80, "cidr_blocks": ["0.0.0.0/0"]}],
    egress=[{"protocol": "-1", "from_port": 0, "to_port": 0, "cidr_blocks": ["0.0.0.0/0"]}],
    tags=tags)
task_sg = aws.ec2.SecurityGroup(
    "task-sg", vpc_id=vpc.id, description="FraudGuard tareas - solo desde el ALB",
    ingress=[{"protocol": "tcp", "from_port": 8000, "to_port": 8000,
              "security_groups": [alb_sg.id]}],
    egress=[{"protocol": "-1", "from_port": 0, "to_port": 0, "cidr_blocks": ["0.0.0.0/0"]}],
    tags=tags)

alb = aws.lb.LoadBalancer("api-alb", load_balancer_type="application",
                          security_groups=[alb_sg.id], subnets=subnets.ids, tags=tags)
tg = aws.lb.TargetGroup(
    "api-tg", port=8000, protocol="HTTP", target_type="ip", vpc_id=vpc.id,
    deregistration_delay=30,
    health_check={"path": "/health", "interval": 15, "healthy_threshold": 2,
                  "unhealthy_threshold": 3, "timeout": 5, "matcher": "200"}, tags=tags)
listener = aws.lb.Listener("api-listener", load_balancer_arn=alb.arn, port=80, protocol="HTTP",
                           default_actions=[{"type": "forward", "target_group_arn": tg.arn}])

# -------------------------------------------------------------------------- ECS
cluster = aws.ecs.Cluster("cluster", name=name,
                          settings=[{"name": "containerInsights", "value": "enabled"}], tags=tags)
log_group = aws.cloudwatch.LogGroup("logs", name=f"/ecs/{name}", retention_in_days=14, tags=tags)


def container_defs(container_name, command=None, port=None):
    def build(args):
        img, bkt, tbl, tpc, lg = args
        d = {"name": container_name, "image": img, "essential": True,
             "environment": [{"name": "BUCKET", "value": bkt},
                             {"name": "TABLE_NAME", "value": tbl},
                             {"name": "TOPIC_ARN", "value": tpc},
                             {"name": "METRICS_NS", "value": METRICS_NS},
                             {"name": "AWS_DEFAULT_REGION", "value": region}],
             "logConfiguration": {"logDriver": "awslogs", "options": {
                 "awslogs-group": lg, "awslogs-region": region,
                 "awslogs-stream-prefix": container_name}}}
        if command:
            d["command"] = command
        if port:
            d["portMappings"] = [{"containerPort": port, "protocol": "tcp"}]
        return json.dumps([d])
    return pulumi.Output.all(image_ref, bucket.id, table.name, topic.arn,
                             log_group.name).apply(build)


def task_def(key, cpu, memory, command=None, port=None):
    return aws.ecs.TaskDefinition(
        f"{key}-task", family=f"{name}-{key}", cpu=str(cpu), memory=str(memory),
        network_mode="awsvpc", requires_compatibilities=["FARGATE"],
        execution_role_arn=exec_role.arn, task_role_arn=task_role.arn,
        runtime_platform={"operating_system_family": "LINUX", "cpu_architecture": "X86_64"},
        container_definitions=container_defs(key, command, port), tags=tags)


api_td = task_def("api", 512, 1024, port=8000)
train_td = task_def("train", 1024, 3072, command=["python", "-m", "src.train"])
drift_td = task_def("drift", 512, 1024, command=["python", "-m", "monitor.drift"])

service = aws.ecs.Service(
    "api-service", name=f"{name}-api", cluster=cluster.arn, task_definition=api_td.arn,
    desired_count=desired, launch_type="FARGATE",
    network_configuration={"subnets": subnets.ids, "security_groups": [task_sg.id],
                           "assign_public_ip": True},
    load_balancers=[{"target_group_arn": tg.arn, "container_name": "api",
                     "container_port": 8000}],
    health_check_grace_period_seconds=60,
    deployment_minimum_healthy_percent=100, deployment_maximum_percent=200,
    deployment_circuit_breaker={"enable": True, "rollback": True},
    propagate_tags="SERVICE", tags=tags,
    opts=pulumi.ResourceOptions(depends_on=[listener, *seed_objects],
                                ignore_changes=["desired_count"]))

# ----------------------------------------------------------------- Autoscaling
scaling_target = aws.appautoscaling.Target(
    "api-scaling", service_namespace="ecs", scalable_dimension="ecs:service:DesiredCount",
    resource_id=pulumi.Output.concat("service/", cluster.name, "/", service.name),
    min_capacity=desired, max_capacity=max_tasks, tags=tags)
aws.appautoscaling.Policy(
    "api-cpu-scaling", policy_type="TargetTrackingScaling",
    resource_id=scaling_target.resource_id, scalable_dimension=scaling_target.scalable_dimension,
    service_namespace=scaling_target.service_namespace,
    target_tracking_scaling_policy_configuration={
        "target_value": 60, "scale_in_cooldown": 120, "scale_out_cooldown": 60,
        "predefined_metric_specification": {"predefined_metric_type": "ECSServiceAverageCPUUtilization"}})
aws.appautoscaling.Policy(
    "api-requests-scaling", policy_type="TargetTrackingScaling",
    resource_id=scaling_target.resource_id, scalable_dimension=scaling_target.scalable_dimension,
    service_namespace=scaling_target.service_namespace,
    target_tracking_scaling_policy_configuration={
        "target_value": 500, "scale_in_cooldown": 120, "scale_out_cooldown": 60,
        "predefined_metric_specification": {
            "predefined_metric_type": "ALBRequestCountPerTarget",
            "resource_label": pulumi.Output.concat(alb.arn_suffix, "/", tg.arn_suffix)}})

# ------------------------------------------------- EventBridge Scheduler (jobs)
sched_role = aws.iam.Role("scheduler-role", assume_role_policy=json.dumps({
    "Version": "2012-10-17", "Statement": [{"Effect": "Allow",
        "Principal": {"Service": "scheduler.amazonaws.com"}, "Action": "sts:AssumeRole"}]}),
    tags=tags)
aws.iam.RolePolicy("scheduler-policy", role=sched_role.id, policy=pulumi.Output.all(
    train_td.arn_without_revision, drift_td.arn_without_revision, exec_role.arn,
    task_role.arn).apply(lambda a: json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": "ecs:RunTask",
         "Resource": [f"{a[0]}:*", f"{a[1]}:*"]},
        {"Effect": "Allow", "Action": "iam:PassRole", "Resource": [a[2], a[3]]}]})))


def schedule(key, expr, td):
    return aws.scheduler.Schedule(
        f"{key}-schedule", name=f"{name}-{key}", schedule_expression=expr,
        schedule_expression_timezone="America/Bogota", flexible_time_window={"mode": "OFF"},
        target={"arn": cluster.arn, "role_arn": sched_role.arn,
                "retry_policy": {"maximum_retry_attempts": 2},
                "ecs_parameters": {"task_definition_arn": td.arn, "launch_type": "FARGATE",
                                   "network_configuration": {"subnets": subnets.ids,
                                                             "security_groups": [task_sg.id],
                                                             "assign_public_ip": True}}})


schedule("retrain-weekly", "cron(0 2 ? * MON *)", train_td)   # lunes 2 a.m.
schedule("drift-daily", "cron(0 6 * * ? *)", drift_td)        # todos los días 6 a.m.

# ------------------------------------------------------------ CloudWatch alarms
alarm_actions = [topic.arn]
aws.cloudwatch.MetricAlarm(
    "alarm-5xx", alarm_description="Errores 5xx en la API de scoring",
    namespace="AWS/ApplicationELB", metric_name="HTTPCode_Target_5XX_Count", statistic="Sum",
    period=300, evaluation_periods=1, threshold=5, comparison_operator="GreaterThanThreshold",
    treat_missing_data="notBreaching", dimensions={"LoadBalancer": alb.arn_suffix},
    alarm_actions=alarm_actions, tags=tags)
aws.cloudwatch.MetricAlarm(
    "alarm-latency", alarm_description="Latencia p95 > 500 ms",
    namespace="AWS/ApplicationELB", metric_name="TargetResponseTime", extended_statistic="p95",
    period=300, evaluation_periods=2, threshold=0.5, comparison_operator="GreaterThanThreshold",
    treat_missing_data="notBreaching", dimensions={"LoadBalancer": alb.arn_suffix},
    alarm_actions=alarm_actions, tags=tags)
aws.cloudwatch.MetricAlarm(
    "alarm-unhealthy", alarm_description="Tareas no saludables detrás del ALB",
    namespace="AWS/ApplicationELB", metric_name="UnHealthyHostCount", statistic="Maximum",
    period=60, evaluation_periods=3, threshold=1, comparison_operator="GreaterThanOrEqualToThreshold",
    treat_missing_data="notBreaching",
    dimensions={"LoadBalancer": alb.arn_suffix, "TargetGroup": tg.arn_suffix},
    alarm_actions=alarm_actions, tags=tags)
aws.cloudwatch.MetricAlarm(
    "alarm-drift", alarm_description="Data drift: reentrenar el modelo",
    namespace=METRICS_NS, metric_name="DataDriftShare", statistic="Maximum",
    period=86400, evaluation_periods=1, threshold=0.15, comparison_operator="GreaterThanThreshold",
    treat_missing_data="notBreaching", alarm_actions=alarm_actions, tags=tags)

dashboard = aws.cloudwatch.Dashboard("dashboard", dashboard_name=name, dashboard_body=pulumi.Output.all(
    alb.arn_suffix, cluster.name, service.name).apply(lambda a: json.dumps({"widgets": [
        {"type": "metric", "x": 0, "y": 0, "width": 12, "height": 6, "properties": {
            "title": "Solicitudes y errores (ALB)", "region": region, "stat": "Sum", "period": 60,
            "metrics": [["AWS/ApplicationELB", "RequestCount", "LoadBalancer", a[0]],
                        [".", "HTTPCode_Target_5XX_Count", ".", "."]]}},
        {"type": "metric", "x": 12, "y": 0, "width": 12, "height": 6, "properties": {
            "title": "Latencia p95 (s)", "region": region, "stat": "p95", "period": 60,
            "metrics": [["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", a[0]]]}},
        {"type": "metric", "x": 0, "y": 6, "width": 12, "height": 6, "properties": {
            "title": "Decisiones del modelo", "region": region, "stat": "Sum", "period": 300,
            "metrics": [[METRICS_NS, "Decisions", "Decision", "APROBAR"],
                        [".", ".", ".", "REVISAR"], [".", ".", ".", "BLOQUEAR"]]}},
        {"type": "metric", "x": 12, "y": 6, "width": 12, "height": 6, "properties": {
            "title": "CPU y tareas en ejecución (ECS)", "region": region, "period": 60,
            "metrics": [["AWS/ECS", "CPUUtilization", "ClusterName", a[1], "ServiceName", a[2],
                         {"stat": "Average"}],
                        ["ECS/ContainerInsights", "RunningTaskCount", "ClusterName", a[1],
                         "ServiceName", a[2], {"stat": "Average", "yAxis": "right"}]]}},
        {"type": "metric", "x": 0, "y": 12, "width": 12, "height": 6, "properties": {
            "title": "Data drift (fracción de variables con PSI > 0.1)", "region": region,
            "stat": "Maximum", "period": 86400,
            "metrics": [[METRICS_NS, "DataDriftShare"], [".", "MaxFeaturePSI"]]}}]})))

# ---------------------------------------------------------------------- FinOps
# El costo es un requisito, no una sorpresa: el stack cuesta ~US$2–3/día (ALB + 2 tareas Fargate
# 24/7). Un presupuesto mensual filtrado por el tag de costo avisa al 80 % de gasto REAL y al
# 100 % de gasto PRONOSTICADO, antes de que llegue la factura. `budgetUsd: 0` lo apaga (p. ej. si
# una SCP de la organización niega Budgets, que es un servicio global con endpoint en us-east-1).
budget_usd = cfg.get_int("budgetUsd")
budget_usd = 100 if budget_usd is None else budget_usd
budget = None
if budget_usd > 0:
    # Budgets publica en el topic de alertas: su política tiene que dejarlo, sin quitarle el
    # acceso al dueño de la cuenta (la política por defecto se reemplaza entera).
    aws.sns.TopicPolicy("alerts-policy", arn=topic.arn, policy=topic.arn.apply(lambda arn: json.dumps({
        "Version": "2012-10-17", "Statement": [
            {"Sid": "Dueno", "Effect": "Allow", "Principal": {"AWS": f"arn:aws:iam::{account}:root"},
             "Action": ["sns:Publish", "sns:Subscribe", "sns:GetTopicAttributes",
                        "sns:SetTopicAttributes"], "Resource": arn},
            {"Sid": "Budgets", "Effect": "Allow", "Principal": {"Service": "budgets.amazonaws.com"},
             "Action": "sns:Publish", "Resource": arn}]})))

    def aviso(umbral, tipo):
        return {"comparison_operator": "GREATER_THAN", "threshold": umbral,
                "threshold_type": "PERCENTAGE", "notification_type": tipo,
                "subscriber_sns_topic_arns": [topic.arn],
                **({"subscriber_email_addresses": [alert_email]} if alert_email else {})}

    budget = aws.budgets.Budget(
        "budget", name=f"{name}-mensual", budget_type="COST", time_unit="MONTHLY",
        limit_amount=str(budget_usd), limit_unit="USD",
        cost_filters=[{"name": "TagKeyValue", "values": [f"user:Project${tags['Project']}"]}],
        notifications=[aviso(80, "ACTUAL"), aviso(100, "FORECASTED")], tags=tags)
    pulumi.export("budget", budget.name)

# ---------------------------------------------------------------------- Outputs
run_task = pulumi.Output.all(cluster.name, subnets.ids, task_sg.id).apply(
    lambda a: (f"--cluster {a[0]} --launch-type FARGATE --network-configuration "
               f"'awsvpcConfiguration={{subnets=[{','.join(a[1])}],securityGroups=[{a[2]}],assignPublicIp=ENABLED}}'"))
pulumi.export("api_url", pulumi.Output.concat("http://", alb.dns_name))
pulumi.export("bucket", bucket.id)
pulumi.export("predictions_table", table.name)
pulumi.export("alerts_topic", topic.arn)
pulumi.export("cluster", cluster.name)
pulumi.export("service", service.name)
pulumi.export("train_task_family", train_td.family)
pulumi.export("drift_task_family", drift_td.family)
pulumi.export("run_task_args", run_task)
pulumi.export("dashboard_url", pulumi.Output.concat(
    "https://", region, ".console.aws.amazon.com/cloudwatch/home?region=", region,
    "#dashboards:name=", dashboard.dashboard_name))
