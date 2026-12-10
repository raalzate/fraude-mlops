# Operación en AWS

La infraestructura es **un proyecto propio** en la raíz del repo, `infra/`, hermano de la app
(`proyect/`). Se declara en Pulumi (Python): `infra/__main__.py`. Un `pulumi up` crea ~45
recursos en ~3 minutos desde AWS CloudShell.

## Dos proyectos, un contrato

| | App (`proyect/`) | Infra (`infra/`) |
|---|---|---|
| Dependencias | `proyect/requirements.txt` (imagen) | `infra/requirements.txt` (Pulumi) |
| Pruebas | `proyect/tests/` | `infra/test_infra.py` (mocks de Pulumi) |
| Qué conoce del otro | nada | el directorio de la app: `Dockerfile`, `data/`, `models/` |

La prueba `test_contrato_entre_proyectos` falla si la app se mueve o pierde el Dockerfile, y la
regla **PUREZA** `infra` frena cualquier `import` de código de la app desde la IaC.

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
cd infra && bash deploy.sh preview                      # el plan, con --refresh
cd infra && CONFIRMAR=dev ALERT_EMAIL=tu@correo.com bash deploy.sh
```

Buenas prácticas de IaC que `deploy.sh` hace cumplir (probadas en `infra/test_infra.py`):

- **Plan antes de cambiar**: sin `CONFIRMAR=<stack>` sólo muestra el plan (`pulumi preview --refresh
  --diff`) y sale con código 3. Aplicar y destruir piden el **nombre** del stack: `CONFIRMAR=prod`
  sobre `dev` no hace nada. `--refresh` compara contra AWS real, así la deriva aparece en el plan.
- **Verificación previa**: sin `aws`, `docker` (con su daemon) o credenciales, falla en el primer
  segundo y no a mitad del despliegue.
- **Providers con versión exacta** en `infra/requirements.txt`: dos máquinas, el mismo plan.
- **Assets con ruta relativa**: el estado no queda atado a la máquina que desplegó.
- **Estado en S3 versionado y sin acceso público**; el stack de configuración (`Pulumi.dev.yaml`)
  se versiona.

## Verificar sin desplegar

Los mocks de Pulumi (`infra/test_infra.py`) verifican la forma de la infraestructura sin
`pulumi up`. Es una señal del gate; sale **OMITIDA** si no existe `infra/venv` — y omitido no es
verde. CI lo crea en cada corrida.

Ver [[Arquitectura]].
