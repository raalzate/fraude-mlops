#!/usr/bin/env bash
# Despliegue de FraudGuard desde AWS CloudShell (o cualquier máquina con AWS CLI + Docker).
#   bash deploy.sh            -> crea/actualiza la infraestructura
#   bash deploy.sh destroy    -> elimina todos los recursos (hacerlo después de la presentación)
#
# El estado de Pulumi se guarda en un bucket S3 propio (backend autogestionado), así se puede
# destruir la infraestructura desde otra sesión de CloudShell.
set -euo pipefail
cd "$(dirname "$0")"
INFRA="$PWD"                 # este proyecto: Pulumi
APP="$(cd ../proyect && pwd)" # el otro proyecto: la imagen que se despliega (Pulumi la construye)

REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-2}}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
STATE_BUCKET="fraudguard-pulumi-state-${ACCOUNT}-${REGION}"
STACK="${STACK:-dev}"
export PULUMI_HOME="${PULUMI_HOME:-/tmp/pulumi-home}"        # plugins fuera del $HOME (1 GB en CloudShell)
export PULUMI_CONFIG_PASSPHRASE="${PULUMI_CONFIG_PASSPHRASE:-}"
export PULUMI_SKIP_UPDATE_CHECK=true
export AWS_REGION="$REGION"

echo "==> Cuenta $ACCOUNT | región $REGION | stack $STACK"

# 1. Pulumi CLI
if ! command -v pulumi >/dev/null; then
  if [ ! -x /tmp/pulumi/bin/pulumi ]; then
    echo "==> Instalando Pulumi CLI"
    curl -fsSL https://get.pulumi.com | sh -s -- --install-root /tmp/pulumi --no-edit-path >/dev/null
  fi
  export PATH="/tmp/pulumi/bin:$PATH"
fi
pulumi version

# 2. Backend de estado en S3
if ! aws s3api head-bucket --bucket "$STATE_BUCKET" 2>/dev/null; then
  echo "==> Creando bucket de estado $STATE_BUCKET"
  if [ "$REGION" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "$STATE_BUCKET" >/dev/null
  else
    aws s3api create-bucket --bucket "$STATE_BUCKET" \
      --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  fi
  aws s3api put-bucket-versioning --bucket "$STATE_BUCKET" --versioning-configuration Status=Enabled
  aws s3api put-public-access-block --bucket "$STATE_BUCKET" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
fi
pulumi login "s3://${STATE_BUCKET}?region=${REGION}" >/dev/null

# 3. Entorno Python del programa Pulumi (en /tmp por espacio)
if [ ! -x /tmp/fg-venv/bin/python ]; then
  echo "==> Creando entorno Python"
  python3 -m venv /tmp/fg-venv
  /tmp/fg-venv/bin/pip install -q --upgrade pip
  /tmp/fg-venv/bin/pip install -q -r requirements.txt
fi
[ -d venv ] && [ ! -L venv ] || ln -sfn /tmp/fg-venv venv   # no pisa un venv local real

pulumi stack select "$STACK" --create >/dev/null
pulumi config set aws:region "$REGION" >/dev/null
[ -n "${ALERT_EMAIL:-}" ] && pulumi config set alertEmail "$ALERT_EMAIL" >/dev/null

if [ "${1:-up}" = "destroy" ]; then
  pulumi destroy --yes --skip-preview
  exit 0
fi

# 4. Crear / actualizar infraestructura (construye y publica la imagen Docker en ECR)
pulumi up --yes --skip-preview
# CloudShell tiene ~16 GB de disco: liberar las capas Docker locales (la imagen ya está en ECR)
docker image prune -af >/dev/null 2>&1 || true
docker builder prune -af >/dev/null 2>&1 || true

URL="$(pulumi stack output api_url)"
echo "==> Esperando a que la API responda en $URL"
for i in $(seq 1 40); do
  if curl -fs "$URL/health" >/dev/null; then break; fi
  sleep 10
done
curl -s "$URL/health"; echo
curl -s -X POST "$URL/predict" -H 'Content-Type: application/json' -d @"$APP/samples/sospechosa.json"; echo
echo
echo "API:        $URL      (demo web en /, documentación en /docs)"
echo "Dashboard:  $(pulumi stack output dashboard_url)"
echo "Reentrenar: bash $INFRA/scripts/run_job.sh train"
echo "Drift:      bash $INFRA/scripts/run_job.sh drift"
