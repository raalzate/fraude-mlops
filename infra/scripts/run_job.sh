#!/usr/bin/env bash
# Ejecuta bajo demanda una tarea Fargate del ciclo MLOps: train | drift
set -euo pipefail
JOB="${1:?uso: run_job.sh train|drift}"
cd "$(dirname "$0")/.."   # infra/: donde vive el stack de Pulumi
export PATH="/tmp/pulumi/bin:$PATH" PULUMI_HOME="${PULUMI_HOME:-/tmp/pulumi-home}" \
       PULUMI_CONFIG_PASSPHRASE="${PULUMI_CONFIG_PASSPHRASE:-}"
CLUSTER=$(pulumi stack output cluster)
FAMILY=$(pulumi stack output ${JOB}_task_family)
ARGS=$(pulumi stack output run_task_args)
TASK=$(eval aws ecs run-task --task-definition "$FAMILY" $ARGS --query 'tasks[0].taskArn' --output text)
echo "Tarea lanzada: $TASK  (esperando que termine...)"
aws ecs wait tasks-stopped --cluster "$CLUSTER" --tasks "$TASK"
aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" \
  --query 'tasks[0].containers[0].{exitCode:exitCode,reason:reason}' --output table
