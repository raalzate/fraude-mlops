# FraudGuard — detección de fraude en transacciones digitales con MLOps en AWS

Prototipo del Taller 3 (Computación distribuida y frameworks para aplicaciones inteligentes, Univalle).
Toma como guía el proyecto [josanabr/mlops-project](https://github.com/josanabr/mlops-project)
(ingesta → limpieza → entrenamiento → API FastAPI → Docker → monitoreo de drift) y lo lleva a un
problema real colombiano: el fraude en pagos digitales (APP, PSE, Bre-B, POS), desplegado en AWS con
Pulumi.

## Arquitectura

![Arquitectura](docs/architecture.png)

```
Cliente / banco ──HTTP──► ALB (2 AZ) ──► ECS Fargate: API FastAPI (2..6 tareas, autoescalado)
                                             │   ├─► S3: registro de modelos (champion)
                                             │   ├─► DynamoDB: log de predicciones (TTL 90 d)
                                             │   ├─► SNS: alerta por transacción BLOQUEADA
                                             │   └─► CloudWatch: logs + métricas de negocio
EventBridge Scheduler ─► ECS Fargate (job) ─► entrenamiento semanal  → S3 (nueva versión, champion/challenger)
                     └─► ECS Fargate (job) ─► monitoreo de drift diario → S3 (reporte) + CloudWatch + SNS
Pulumi (IaC) ─► construye la imagen Docker, la publica en ECR y crea todo lo anterior
```

## Estructura

| Ruta | Contenido |
|---|---|
| `data/generate_data.py` | Generador de transacciones sintéticas (train / test / producción con drift) |
| `src/features.py` | Limpieza y feature engineering compartidos |
| `src/train.py` | Entrenamiento, evaluación, registro versionado y promoción champion/challenger |
| `app/main.py` | API FastAPI (`/predict`, `/predict/batch`, `/health`, `/model`) + demo web |
| `monitor/drift.py` | PSI por variable, reporte HTML en S3, métrica y alerta de drift |
| `scripts/load_test.py` | Prueba de carga contra la API desplegada |

La infraestructura como código (Pulumi), `deploy.sh` y `run_job.sh` viven en el proyecto
hermano `../infra/` (ver su README): este proyecto sólo le entrega el `Dockerfile`, `data/` y `models/`.

## Uso local

```bash
make setup && source .venv/bin/activate
make data train test     # genera datos, entrena (v1 en models/) y corre las pruebas
make api                 # http://localhost:8000  (demo) y /docs
make drift               # reporte en reports/latest.html
```

## Despliegue en AWS (CloudShell)

```bash
unzip fraudguard.zip && cd infra
ALERT_EMAIL=tu@correo.com bash deploy.sh    # muestra el plan y se detiene (no cambia nada)
CONFIRMAR=dev ALERT_EMAIL=tu@correo.com bash deploy.sh   # aplica: ~8-10 min; confirmá la suscripción SNS
bash scripts/run_job.sh train               # reentrenamiento bajo demanda
bash scripts/run_job.sh drift               # monitoreo bajo demanda
CONFIRMAR=dev bash deploy.sh destroy        # eliminar todo al terminar (sin CONFIRMAR sólo muestra el plan)
```

Costo aproximado mientras está encendido: ~US$2–3 por día (ALB + 2 tareas Fargate + IPs públicas).

## Resultados del modelo (test, 30.000 transacciones, 1,8 % fraude)

ROC-AUC 0,944 · PR-AUC 0,537 · recall 79 % en el umbral de revisión (0,60) · 57 % de los fraudes
bloqueados automáticamente (umbral 0,90) con precisión del 47 %.

## Evidencia del despliegue (28-nov-2026, us-east-2)

- `pulumi up`: 45 recursos en ~3 min desde CloudShell.
- Prueba de carga: 8.000 solicitudes, 30 clientes concurrentes, 0 errores; 58 req/s con p50 175 ms tras reutilizar los clientes boto3 (antes 14 req/s).
- Autoescalado: el servicio pasó de 2 a 3 tareas por CPU > 60 %.
- Reentrenamiento como tarea Fargate: versión `v20261128-154311` registrada y promovida; la API la cargó en caliente.
- Drift sobre 5.341 predicciones reales en DynamoDB: 22 % de variables con PSI > 0,1 → alarma `alarm-drift` en estado ALARM.

> Los datos son sintéticos (los transaccionales reales están protegidos por la Ley 1581 de 2012).
> El pipeline es agnóstico: basta reemplazar `data/*.csv` por datos reales con el mismo esquema.
