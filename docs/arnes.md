# El arnés de FraudGuard

Este documento describe **el arnés de este repo**: qué se verifica, con qué comando, y qué error
atrapa cada freno. Lo citan `CONSTITUTION.md`, los subagentes y el comando `/harness-audit`.

Se llenó al portar el arnés ([raalzate/agent-harness](https://github.com/raalzate/agent-harness))
y se actualiza cuando cambia una señal. Si acá dice algo que ningún comando hace cumplir, eso es el bug.

## El gate

El entregable es **una** línea: `node scripts/gate.mjs` (desde `proyect/`: `make gate`).
Lo corren los tres actores con el mismo comando: el humano, el agente (subagente `gate-runner`)
y CI (`.github/workflows/ci.yml`).

| Señal | Comando | Qué error atrapa que ninguna otra ve |
|---|---|---|
| harness self-test | `node scripts/harness-selftest.mjs` | un hook roto o un config que apunta a la nada: fallan en silencio |
| docs link-check | `node scripts/docs-linkcheck.mjs` | un puntero roto manda al agente a leer un archivo que no existe |
| convention lint | `node scripts/repo-lint.mjs` | las reglas de este repo que ningún compilador ve |
| artifacts in place | `node scripts/artifacts-check.mjs` | un plan suelto en el repo cuando el trabajo vive en el gestor |
| github plan | `node scripts/github-plan.mjs check` | una issue sin milestone o un label que GitHub descarta en silencio ([github.md](github.md)) |
| sandbox | `node scripts/sandbox-check.mjs` | una caja laxa (comodines, AWS, escape a sin-sandbox) o el sandbox de Claude Code y el devcontainer con políticas distintas |
| wiki | `node scripts/wiki-sync.mjs check` | un `[[Enlace]]` sin página, una página huérfana o una ruta del código que ya no existe (fuente en `wiki/`) |
| ruff | `node scripts/en-app.mjs ruff check .` | imports muertos, nombres indefinidos y sentencias mal formadas que sólo explotan en runtime o en la tarea Fargate |
| pytest | `node scripts/en-app.mjs python -m pytest -q --cov=… --cov-fail-under=75` | comportamiento por capa, champion sobre el piso de calidad de `config.yml` y cobertura ≥ 75 % (ver wiki «Validaciones y pruebas») |
| infra: ruff | `node scripts/en-app.mjs --proyecto infra ruff check .` | errores del programa Pulumi: la señal ruff de la app no ve `infra/` |
| infra: pulumi mocks | `node scripts/en-app.mjs --proyecto infra venv-python -m pytest -q test_infra.py` | la infraestructura AWS sin `pulumi up` y el contrato entre proyectos; OMITIDA sin `infra/venv` |

El repo tiene **dos proyectos**: la app en `proyect/` y la IaC en `infra/`. El gate lanza las
señales desde la raíz y sin shell, por eso las de cada stack pasan por `scripts/en-app.mjs`
(`--proyecto infra` para la IaC), que fija el directorio y resuelve el intérprete.

Una señal **omitida** no es verde, y el modo `fast` tampoco es entregable: omite las señales lentas.

## Los hooks

| Evento | Hook | Qué hace |
|---|---|---|
| SessionStart | `session-start.mjs` | imprime rama, HEAD, cambios sin commitear y `STATUS.md` |
| UserPromptSubmit | `ask-first.mjs` | una pregunta se contesta; sobre una pregunta no se actúa |
| UserPromptSubmit | `sdd-router.mjs` | pone el criterio delante del agente según el tamaño del pedido |
| PreToolUse | `protected-paths.mjs` | secretos, modelos registrados, CSV generados y derivados no los edita el agente |
| PreToolUse | `bash-guard.mjs` | comandos irreversibles (`deploy.sh destroy`, `pulumi destroy`) o que saltan la verificación |
| PreToolUse | `deploy-guard.mjs` | desplegar por fuera de `node scripts/deploy.mjs aws-dev` / `aws-prod` pregunta al humano |
| PreToolUse | `reuse-guard.mjs` | un cliente S3 directo cuando ya existe `proyect/src/storage.py` |
| PostToolUse | `post-edit-check.mjs` | corre el lint del archivo tocado y marca el gate pendiente |
| Stop | `gate-stop.mjs` | no se cierra con código editado y gate sin correr |
| SubagentStop | `subagent-contract.mjs` | un subagente sensor no cierra sin su veredicto |

Contrato: exit 0 = seguir, exit 2 = bloquear (stderr es lo único que el agente lee). Un config
ausente o inválido **deja pasar**: el arnés no puede bloquear al humano por estar roto.

## Reglas activas

```bash
node scripts/repo-lint.mjs --rules
```

Cada regla vive en `.claude/harness.config.json` y **cada una tiene detrás una cicatriz de este
repo** (`docs/gotchas.md`). Una regla sin incidente detrás se saca: entrena al equipo a ignorar los
frenos.

| Regla | Qué protege | Cicatriz |
|---|---|---|
| PUREZA `proyect/src` | `src/` no importa API, nube ni Pulumi (boto3 sólo en `storage.py`) | el entrenamiento y los tests corren offline |
| PUREZA `infra` | la IaC no importa código de la app (`src`, `app`, `monitor`, sklearn, pandas) | dos proyectos con contrato por directorio |
| DEPS `requirements.txt` | Pulumi, pytest y mlflow no entran a la imagen Docker | imagen de producción mínima |
| FUENTEUNICA `CALIDAD` | el piso de calidad del modelo se lee de `config.yml` (un solo lector: la promoción) | un modelo que pasa la promoción y cae en otro lado |
| FUENTEUNICA `UMBRALES` | los umbrales de decisión se leen de `config.yml` | API y entrenamiento evalúan con los mismos cortes |
| INVARIANTE `Dockerfile` | `--timeout-keep-alive 75` y `USER appuser` | 502 intermitentes del ALB |
| INVARIANTE `proyect/app/main.py` | caché de clientes boto3 | 14 → 58 req/s en la prueba de carga |
| INVARIANTE `infra/deploy.sh` | `docker image prune -af` tras publicar | disco lleno en CloudShell |
| PATRON `BOTO3_POR_REQUEST` | ningún `boto3.client(` suelto en la API | misma de la caché |
| PATRON `EXCEPT_DESNUDO` | nada de `except:` en código de la imagen | tareas Fargate que fallan sin motivo |

## Qué NO verifica ninguna máquina

- La calidad del modelo **más allá del piso**: el gate verifica que el champion cumpla
  `quality` de `proyect/config.yml`, pero que ese piso sea el correcto para el negocio lo decide el humano.
- Que los **umbrales** de `proyect/config.yml` (revisar 0,60 / bloquear 0,90) sigan siendo
  los correctos para el negocio: lo decide el humano.
- El **despliegue real** en AWS (`infra/deploy.sh`): costo, permisos IAM y alarmas sólo se
  ven con `pulumi up`; los mocks de infra cubren la forma, no el comportamiento en la nube.
- Tipos: no hay `mypy` en el gate todavía (deuda en `STATUS.md`).

Escribirlo acá es la diferencia entre una deuda declarada y un agujero tácito.
