# Operación en AWS

La infraestructura completa se declara en Pulumi (Python): `proyect/infra/__main__.py`. Un
`pulumi up` crea ~45 recursos en ~3 minutos desde AWS CloudShell.

| Recurso | Para qué |
|---|---|
| ECR + imagen Docker | Pulumi construye la imagen y la publica |
| ALB (2 AZ) | entrada HTTP a la API |
| ECS Fargate Service | API, 2..6 tareas con autoescalado por CPU |
| ECS Task Definitions + EventBridge Scheduler | jobs de entrenamiento (semanal) y drift (diario) |
| S3 (versionado, cifrado, privado) | registro de modelos, datos de referencia y reportes |
| DynamoDB (TTL 90 d) | log de predicciones |
| SNS | alertas: BLOQUEAR y drift |
| CloudWatch | logs, métricas de negocio, dashboard y alarmas |

## Desplegar

Desplegar cuesta dinero (~US$2–3/día) y no tiene ctrl-Z: **lo confirma el humano**. El agente no
puede lanzar `deploy.sh` sin pregunta (hook `deploy-guard`) y no puede destruir nunca (`bash.deny`).

```bash
node scripts/deploy.mjs aws-dev           # el camino declarado
# desde CloudShell, a mano:
cd proyect && ALERT_EMAIL=tu@correo.com bash deploy.sh
```

## Verificar sin desplegar

Los mocks de Pulumi (`proyect/infra/test_infra.py`) verifican la forma de la infraestructura sin
`pulumi up`. Es una señal del gate; sale **OMITIDA** si no existe el venv de infra — y omitido no es
verde.

Ver [[Arquitectura]].
