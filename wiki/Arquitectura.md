# Arquitectura

**Una sola imagen Docker, tres roles** que comparten el mismo núcleo:

| Rol | Entrada | Cuándo corre |
|---|---|---|
| API | `uvicorn app.main:app` | siempre (ECS Service, 2..6 tareas) |
| Entrenamiento | `python -m src.train` | semanal (EventBridge Scheduler → tarea Fargate) |
| Drift | `python -m monitor.drift` | diario (EventBridge Scheduler → tarea Fargate) |

```
Cliente ──HTTP──► ALB ──► ECS Fargate: API FastAPI
                             ├─► S3: registro de modelos (champion)
                             ├─► DynamoDB: log de predicciones (TTL 90 d)
                             ├─► SNS: alerta por BLOQUEAR
                             └─► CloudWatch: logs + métricas de negocio
Scheduler ─► Fargate job ─► entrenamiento semanal → S3 (versión nueva, champion/challenger)
          └► Fargate job ─► drift diario → S3 (reporte) + CloudWatch + SNS
```

## Capas y reglas

| Directorio | Responsabilidad | Regla del arnés |
|---|---|---|
| `proyect/src/` | features, entrenamiento, storage | **PUREZA**: no importa FastAPI, Pulumi ni boto3 (salvo `storage.py`) |
| `proyect/app/` | API FastAPI | **PATRON** `BOTO3_POR_REQUEST`: clientes boto3 sólo por `aws()` (caché) |
| `proyect/monitor/` | PSI, reporte, alerta | depende de `src/`, nunca al revés |
| `infra/` (otro proyecto) | Pulumi | no importa la app (**PUREZA** `infra`); la app no instala Pulumi (**DEPS**) |

`proyect/src/storage.py` es el único adaptador a la nube: con `BUCKET` escribe en S3, sin él en disco
local. Esa decisión es la que hace posible el principio **P4 — offline primero**.

## Invariantes con cicatriz

- `--timeout-keep-alive 75` en el `Dockerfile`: mayor que el *idle timeout* del ALB (60 s). Sin eso
  hubo 502 intermitentes bajo carga.
- Caché de clientes boto3 en la API: de 14 a 58 req/s en la prueba de carga.
- `docker image prune -af` tras publicar en ECR: CloudShell tiene ~16 GB de disco.

Cada una es una regla **INVARIANTE** de `node scripts/repo-lint.mjs`. Ver [[Arnés y proceso de desarrollo]].
