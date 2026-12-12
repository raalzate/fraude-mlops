#!/usr/bin/env bash
# Ejecuta bajo demanda una tarea Fargate del ciclo MLOps: train | drift
#
#   bash run_job.sh train               -> en el stack `dev`
#   STACK=prod bash run_job.sh drift    -> en el stack `prod`
set -euo pipefail
JOB="${1:?uso: [STACK=<stack>] run_job.sh train|drift}"
cd "$(dirname "$0")/.."   # infra/: donde vive el stack de Pulumi
# /tmp/pulumi es donde deploy.sh instala el CLI en CloudShell: sólo se usa si no hay otro.
command -v pulumi >/dev/null || export PATH="/tmp/pulumi/bin:$PATH"
export PULUMI_HOME="${PULUMI_HOME:-/tmp/pulumi-home}" \
       PULUMI_CONFIG_PASSPHRASE="${PULUMI_CONFIG_PASSPHRASE:-}" PULUMI_SKIP_UPDATE_CHECK=true
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-2}}"
export AWS_REGION="$REGION"
STACK="${STACK:-dev}"
# Por qué login + select explícitos: con dev y prod vivos en la misma cuenta, «el último stack
# seleccionado» es una moneda al aire; un reentrenamiento lanzado en prod creyendo que era dev
# promueve un champion en el ambiente equivocado. Mismo backend que deploy.sh.
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
pulumi login "s3://fraudguard-pulumi-state-${ACCOUNT}-${REGION}?region=${REGION}" >/dev/null
pulumi stack select "$STACK"
echo "==> Job $JOB | cuenta $ACCOUNT | región $REGION | stack $STACK"
CLUSTER=$(pulumi stack output cluster)
FAMILY=$(pulumi stack output ${JOB}_task_family)
ARGS=$(pulumi stack output run_task_args)
TASK=$(eval aws ecs run-task --task-definition "$FAMILY" $ARGS --query 'tasks[0].taskArn' --output text)
echo "Tarea lanzada: $TASK  (esperando que termine...)"
aws ecs wait tasks-stopped --cluster "$CLUSTER" --tasks "$TASK"
aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" \
  --query 'tasks[0].containers[0].{exitCode:exitCode,reason:reason}' --output table
