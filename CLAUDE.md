# Instrucciones del agente — FraudGuard

@CONSTITUTION.md

---

## El arnés (leer antes de tocar nada)

- **Nada se entrega sin el gate verde.** Es la única definición de entregable:
  `node scripts/gate.mjs`. La versión rápida (`node scripts/gate.mjs fast`) omite señales
  lentas: es señal de desarrollo, **no** entregable. Una señal omitida no es verde.
- Cómo está montado (hooks, subagentes, comandos, rutas protegidas): `docs/arnes.md`.
- Antes de escribir código: ¿ya existe la abstracción? S3/disco va por `proyect/src/storage.py`;
  features por `proyect/src/features.py`; clientes boto3 de la API por `aws()` en `proyect/app/main.py`.
- El trabajo vive en GitHub: milestone por release, issue con criterios, PR que la cierra
  (`docs/github.md`). Ninguna issue sin milestone; el plan base es `.github/plan.json`.
- La documentación del proyecto es la wiki: fuente en `wiki/`, verificada por el gate y publicada
  con `node scripts/wiki-sync.mjs publish --apply`. Un cambio que la vuelve falsa la arregla en el
  mismo commit. `docs/` es la documentación del arnés.
- Trabajo de tamaño feature → ruta SDD (`docs/sdd.md`). Saltarla se **declara** en una línea;
  no se omite en silencio.
- Un incidente que costó tiempo termina en `/lesson`: mecanismo más fuerte disponible
  (test > lint/hook > comando > markdown), validado con el gate.

## Sobre el proyecto

FraudGuard: detección de fraude en pagos digitales colombianos (APP, PSE, Bre-B, POS) con un ciclo
MLOps completo en AWS — prototipo del Taller 3 de la maestría (Univalle). Los datos son
**sintéticos** (los reales están protegidos por la Ley 1581 de 2012): nunca se suben datos reales
al repo. Restricción que manda: todo corre **offline** (sin `BUCKET` usa disco local) para que
entrenamiento, drift y tests no dependan de AWS.

## Arquitectura en una frase

Una sola imagen Docker con tres roles (API FastAPI, entrenamiento semanal y monitoreo de drift
diario) que comparten `src/`; Pulumi crea ALB + ECS Fargate + S3 + DynamoDB + SNS + CloudWatch.

**Dos proyectos, un gate**: la app (`proyect/`) y la infraestructura (`infra/`). Su único
contrato es el directorio de la app (Dockerfile, `data/`, `models/`): `infra/` no importa código de
la app (PUREZA `infra`) y la app no instala Pulumi (DEPS). Decisión: `docs/decisions/0001-infra-proyecto-propio.md`.

```
proyect/                 el proyecto Python (todo comando del stack corre desde acá)
  src/                   núcleo compartido: features, entrenamiento, storage (S3 | disco)
  app/                   API FastAPI (/predict, /predict/batch, /health, /model) + demo web
  monitor/               PSI por variable, reporte HTML, métrica y alerta de drift
  data/                  generador de transacciones sintéticas + CSV generados
  models/                registro versionado de modelos (lo escribe src.train)
  scripts/               prueba de carga
infra/                   el OTRO proyecto: IaC en Pulumi (Python) + mocks, deploy.sh, run_job.sh
scripts/, .claude/, .githooks/   el arnés (node)
```

## Sandbox

El agente trabaja en una caja (`.claude/sandbox.policy.json`): red sólo a GitHub/PyPI/npm, sin AWS,
sin leer `~/.aws` ni `~/.ssh`. La aplica el humano (`! node scripts/sandbox-apply.mjs --apply`);
para correr desatendido, `.devcontainer/`. Si un comando necesita salir de la caja, se le pide al
humano: no se busca el rodeo.

## Reglas de desarrollo

- **Las dependencias van `app/` y `monitor/` → `src/`, nunca al revés.** `src/` no importa FastAPI,
  Pulumi ni boto3 (salvo `storage.py`). Lo hace cumplir la regla PUREZA.
- Umbrales de decisión, rutas de datos y parámetros del modelo viven en `proyect/config.yml`:
  se leen por clave, no se cablean (regla FUENTEUNICA `UMBRALES`).
- `models/` y `data/*.csv` son derivados: se regeneran con `python -m src.train` y
  `python data/generate_data.py`, no se editan.
- `requirements.txt` es la imagen de producción: herramientas de test/infra van en
  `requirements-dev.txt` / `infra/requirements.txt` (regla DEPS). Nada de `pip install` suelto.
- Desplegar/destruir en AWS cuesta dinero y no tiene ctrl-Z: lo confirma el humano
  (`node scripts/deploy.mjs aws-dev`; `deploy.sh destroy` está denegado al agente).

## Antes de dar algo por terminado

```bash
node scripts/gate.mjs        # EL entregable   (desde proyect/: make gate)
node scripts/gate.mjs fast   # señal de desarrollo, no entregable
```

- CI corre **el mismo** gate. No mergear en rojo.
- Pre-commit real: `git config core.hooksPath .githooks`. Saltarse la verificación está prohibido:
  si el gate estorba, se arregla el gate.
- **Pruebas para `src/`, `app/` y `monitor/`:** toda función nueva o cambio de comportamiento lleva
  prueba en `proyect/tests/`. Si un test rojo refleja un cambio *intencional*, se actualiza el
  test en un commit aparte (no se debilita la aserción).

## Estilo

- Código, comentarios y docs en español, siguiendo el estilo del archivo vecino. Los comentarios
  explican el **porqué**.
- No agregar dependencias sin necesidad clara; si entran, con versión fija.
