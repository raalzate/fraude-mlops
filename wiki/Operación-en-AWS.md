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

## Ambientes: crear y destruir `dev` y `prod`

Un solo programa Pulumi, un stack por ambiente. `STACK` elige el stack (default `dev`) y prefija
todos los recursos (`fraudguard-dev-…`, `fraudguard-prod-…`): los dos conviven en la misma cuenta
sin pisarse. `CONFIRMAR` tiene que nombrar **ese** stack.

| | `dev` | `prod` |
|---|---|---|
| Plan | `node scripts/deploy.mjs aws-dev` | `node scripts/deploy.mjs aws-prod` |
| Crear / actualizar | `cd infra && CONFIRMAR=dev bash deploy.sh` | `cd infra && STACK=prod CONFIRMAR=prod ALERT_EMAIL=… bash deploy.sh` |
| Jobs bajo demanda | `bash infra/scripts/run_job.sh train` | `STACK=prod bash infra/scripts/run_job.sh train` |
| Destruir (humano) | `cd infra && CONFIRMAR=dev bash deploy.sh destroy` | `cd infra && STACK=prod CONFIRMAR=prod bash deploy.sh destroy` |

`aws-prod` no declara `requires`, así que rigen **todas** las precondiciones de `deploy.mjs`,
incluida `synced`: a prod llega lo que está en `origin/main` y pasó el gate. El destroy no deja
huérfanos (bucket con `force_destroy`, ECR con `force_delete`, DynamoDB sin protección contra
borrado: `test_destruir_no_deja_recursos_huerfanos`); sólo queda el bucket del estado de Pulumi,
a propósito, para poder recrear el ambiente. `run_job.sh` entra al backend y selecciona `STACK`
antes de leer outputs (`test_run_job_opera_sobre_el_stack_pedido`): un reentrenamiento nunca cae
en «el último stack seleccionado».

## Operar: ver la infraestructura, la salud, los logs y los costos

Un solo camino para **mirar** la nube: `scripts/ops.mjs`. Configuración en el bloque `ops` de
`.claude/harness.config.json` (cuenta, región, perfil, tag, servicio y log group).

```bash
node scripts/ops.mjs infra                        # recursos con Project=FraudGuard, por servicio
node scripts/ops.mjs salud                        # tareas ECS deseadas/corriendo, targets del ALB
node scripts/ops.mjs logs --desde 1h --filtro ERROR
node scripts/ops.mjs costos                       # FinOps: gasto del mes por servicio + pronóstico
```

Tres guardas por código, que la señal `ops: sólo lectura y alcance` del gate prueba con cebos
(`node scripts/ops.mjs check`):

1. **Sólo lectura**: una operación que no sea `describe/list/get/tail/filter/lookup` se rechaza
   antes de llamar a AWS.
2. **Alcance de cuenta**: si la identidad no es de `ops.account`, no lee nada (sale con código 4).
3. **Alcance de proyecto**: el inventario filtra por el tag `Project=FraudGuard`; lo de otros
   proyectos de la misma cuenta no aparece.

**Quién lo corre.** El sandbox no deja leer `~/.aws` y la política no admite `excludedCommands`
(un agujero en la caja). Así que la credencial es del humano: corre `! node scripts/ops.mjs …` y
la salida queda en la conversación, donde el agente la lee. El agente tiene la capacidad; la
credencial no.

### Frenos de alcance (`bash.deny` / `bash.ask`)

| Intento | Freno | Por qué |
|---|---|---|
| `aws <servicio> update-…/delete-…/put-…`, `aws s3 cp/sync/rm` | deny | cambia la nube por fuera del IaC: deriva que el próximo `up` pisa |
| `--profile <otro>` / `AWS_PROFILE=<otro>` | deny | otra cuenta es otro proyecto |
| `gh repo delete/archive`, `gh api -X DELETE` | deny | sin ctrl-Z, no es trabajo del proyecto |
| `aws …` de lectura directa | ask | sin guarda de cuenta ni filtro por tag: el camino es `ops.mjs` |
| `gh issue/pr/release … create/close/merge` | ask | escribe en GitHub, lo ve el equipo |
| editar `scripts/ops.mjs` o `scripts/release.mjs` | ask | quien edita la guarda la desarma |

## FinOps: el costo es un requisito, no una sorpresa

El stack cuesta ~US$2–3/día (ALB y 2 tareas Fargate encendidas 24/7). Tres piezas, probadas en
`infra/test_infra.py`:

- **Tag de costo**: todo recurso etiquetable lleva `Project=FraudGuard`. La prueba falla si uno
  nuevo no lo lleva; los tipos que AWS no deja etiquetar están listados con su porqué.
- **Presupuesto mensual** (`aws.budgets.Budget`, `pulumi config set budgetUsd 100`): filtra por el
  tag y avisa al 80 % del gasto real y al 100 % del pronosticado, al topic SNS de alertas (y al
  correo de `alertEmail`).
- **Ver el gasto**: `node scripts/ops.mjs costos` (gasto del mes por servicio y pronóstico).

Una vez por cuenta, en Billing → *Cost allocation tags*, hay que **activar** `Project`: sin eso, el
filtro por tag de Cost Explorer y del presupuesto da cero.

Riesgo conocido: la SCP de la organización niega `us-east-1`, y Budgets y Cost Explorer son
servicios globales con endpoint allí. Si `deploy.sh preview` falla en el presupuesto,
`pulumi config set budgetUsd 0` lo apaga sin tocar el resto.

## Verificar sin desplegar

Los mocks de Pulumi (`infra/test_infra.py`) verifican la forma de la infraestructura sin
`pulumi up`. Es una señal del gate; sale **OMITIDA** si no existe `infra/venv` — y omitido no es
verde. CI lo crea en cada corrida.

Ver [[Arquitectura]].
