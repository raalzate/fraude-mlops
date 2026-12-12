# FraudGuard — infraestructura como código (Pulumi + AWS)

Proyecto hermano de la app (`../proyect`). Crea ALB + ECS Fargate (API, jobs de entrenamiento y
drift) + S3 + DynamoDB + SNS + EventBridge Scheduler + CloudWatch, y construye la imagen Docker de la
app para publicarla en ECR.

**Contrato con la app:** sólo su directorio (`Dockerfile`, `data/`, `models/`). Este proyecto no
importa código de la app (regla PUREZA `infra`); `pulumi config set appDir <ruta>` la ubica si vive
en otro lado. Decisión: `../docs/decisions/0001-infra-proyecto-propio.md`.

| Archivo | Qué es |
|---|---|
| `__main__.py` | el programa Pulumi |
| `test_infra.py` | mocks de Pulumi: forma de la infra y contrato entre proyectos, sin AWS |
| `deploy.sh` | despliegue desde CloudShell (estado de Pulumi en S3) |
| [run_job.sh](scripts/run_job.sh) | lanza bajo demanda la tarea Fargate `train` o `drift` |
| [aws-cli.md](aws-cli.md) | la misma infraestructura traducida a AWS CLI, paso a paso (crear, verificar, destruir) |

## Probar sin AWS

```bash
python3 -m venv venv && venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest -q test_infra.py
# o desde la raíz, como el gate:  node scripts/en-app.mjs --proyecto infra venv-python -m pytest -q test_infra.py
```

## Desplegar (lo confirma el humano: cuesta ~US$2–3/día)

```bash
bash deploy.sh preview                          # sólo el plan (con --refresh: ve la deriva)
ALERT_EMAIL=tu@correo.com bash deploy.sh        # muestra el plan y se detiene
CONFIRMAR=dev ALERT_EMAIL=tu@correo.com bash deploy.sh   # aplica en el stack dev
bash scripts/run_job.sh train
bash deploy.sh destroy                         # muestra qué borraría y se detiene
CONFIRMAR=dev bash deploy.sh destroy           # al terminar: borra el stack dev
```

Producción es otro stack del mismo programa: `STACK=prod` delante de cada comando, y
`CONFIRMAR=prod` para aplicar o destruir (`STACK=prod bash scripts/run_job.sh train` para los jobs).
Detalle en la wiki, página «Operación en AWS».
