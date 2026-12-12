#!/usr/bin/env bash
# Despliegue de FraudGuard desde AWS CloudShell (o cualquier máquina con AWS CLI + Docker).
#
#   bash deploy.sh preview                  -> sólo el plan: qué se crearía, cambiaría o borraría
#   bash deploy.sh                          -> muestra el plan y se detiene (no cambia nada)
#   CONFIRMAR=dev bash deploy.sh            -> aplica el plan en el stack `dev`
#   bash deploy.sh destroy                  -> muestra qué se borraría y se detiene
#   CONFIRMAR=dev bash deploy.sh destroy    -> elimina todos los recursos del stack `dev`
#   STACK=prod CONFIRMAR=prod bash deploy.sh [destroy]  -> lo mismo sobre el stack `prod`
#
# Por qué CONFIRMAR con el NOMBRE del stack: aplicar y destruir no tienen ctrl-Z, y `!` en Claude
# Code no es interactivo (no puede contestar el «¿continuar?» de Pulumi). Escribir el nombre del
# stack es la confirmación explícita, y que no coincida (otro stack, otra cuenta) frena.
# Por qué --refresh: compara contra lo que hay de verdad en AWS, no sólo contra el estado guardado;
# así un cambio hecho a mano en la consola (deriva) aparece en el plan en vez de pisarse en silencio.
#
# El estado de Pulumi se guarda en un bucket S3 propio (backend autogestionado), así se puede
# destruir la infraestructura desde otra sesión de CloudShell.
set -euo pipefail
cd "$(dirname "$0")"
INFRA="$PWD"                 # este proyecto: Pulumi
APP="$(cd ../proyect && pwd)" # el otro proyecto: la imagen que se despliega (Pulumi la construye)

ACCION="${1:-up}"
case "$ACCION" in
  up|preview|destroy) ;;
  *) echo "uso: [CONFIRMAR=<stack>] bash deploy.sh [up|preview|destroy]" >&2; exit 2 ;;
esac

# 0. Verificación previa: fallar en el primer segundo, no a mitad de un `pulumi up` con la
#    infraestructura a medio cambiar (incidente: sin Docker, el build falló a los 30 s).
falta=()
for cmd in aws python3 curl; do command -v "$cmd" >/dev/null || falta+=("$cmd"); done
if [ "$ACCION" = "up" ]; then
  # Pulumi construye la imagen: hace falta Docker con el daemon corriendo.
  if ! command -v docker >/dev/null; then falta+=("docker")
  elif ! docker info >/dev/null 2>&1; then
    echo "✗ Docker está instalado pero el daemon no responde (docker info). Arrancalo y reintentá." >&2; exit 1
  fi
fi
if [ "${#falta[@]}" -gt 0 ]; then
  echo "✗ Faltan herramientas: ${falta[*]}. AWS CloudShell trae todas." >&2; exit 1
fi

REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-2}}"
IDENTIDAD="$(aws sts get-caller-identity --query '[Account,Arn]' --output text)" \
  || { echo "✗ Sin credenciales AWS válidas (¿AWS_PROFILE?)." >&2; exit 1; }
ACCOUNT="${IDENTIDAD%%[[:space:]]*}"
STATE_BUCKET="fraudguard-pulumi-state-${ACCOUNT}-${REGION}"
STACK="${STACK:-dev}"
export PULUMI_HOME="${PULUMI_HOME:-/tmp/pulumi-home}"        # plugins fuera del $HOME (1 GB en CloudShell)
export PULUMI_CONFIG_PASSPHRASE="${PULUMI_CONFIG_PASSPHRASE:-}"
export PULUMI_SKIP_UPDATE_CHECK=true
export AWS_REGION="$REGION"

echo "==> Cuenta $ACCOUNT | región $REGION | stack $STACK | acción $ACCION"
echo "    identidad: ${IDENTIDAD#*[[:space:]]}"

# 1. Pulumi CLI
if ! command -v pulumi >/dev/null; then
  if [ ! -x /tmp/pulumi/bin/pulumi ]; then
    echo "==> Instalando Pulumi CLI"
    curl -fsSL https://get.pulumi.com | sh -s -- --install-root /tmp/pulumi --no-edit-path >/dev/null
  fi
  export PATH="/tmp/pulumi/bin:$PATH"
fi
pulumi version

# 2. Backend de estado en S3 (versionado y sin acceso público: el estado describe toda la cuenta)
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

# 3. Entorno Python del programa Pulumi (en /tmp por espacio). Se reinstala SIEMPRE desde
#    requirements.txt (versiones exactas): un venv viejo con otro provider cambia el plan.
VENV="${FG_VENV:-/tmp/fg-venv}"
if [ ! -x "$VENV/bin/python" ]; then
  echo "==> Creando entorno Python"
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q --upgrade pip
fi
"$VENV/bin/pip" install -q -r requirements.txt
[ -d venv ] && [ ! -L venv ] || ln -sfn "$VENV" venv   # no pisa un venv local real

pulumi stack select "$STACK" --create >/dev/null
pulumi config set aws:region "$REGION" >/dev/null
[ -n "${ALERT_EMAIL:-}" ] && pulumi config set alertEmail "$ALERT_EMAIL" >/dev/null

confirmado() { [ "${CONFIRMAR:-}" = "$STACK" ]; }

if [ "$ACCION" = "preview" ]; then
  pulumi preview --refresh --diff
  exit 0
fi

if [ "$ACCION" = "destroy" ]; then
  if ! confirmado; then
    pulumi destroy --preview-only
    echo
    echo "==> Nada fue borrado. Para destruir el stack '$STACK' de la cuenta $ACCOUNT:"
    echo "    CONFIRMAR=$STACK bash $INFRA/deploy.sh destroy"
    exit 3
  fi
  pulumi destroy --yes
  exit 0
fi

# 4. Crear / actualizar infraestructura (construye y publica la imagen Docker en ECR)
if ! confirmado; then
  pulumi preview --refresh --diff
  echo
  echo "==> Nada fue aplicado. Revisá el plan; para aplicarlo en el stack '$STACK':"
  echo "    CONFIRMAR=$STACK bash $INFRA/deploy.sh"
  exit 3
fi
pulumi up --yes --refresh --diff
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
echo "Reentrenar: STACK=$STACK bash $INFRA/scripts/run_job.sh train"
echo "Drift:      STACK=$STACK bash $INFRA/scripts/run_job.sh drift"
