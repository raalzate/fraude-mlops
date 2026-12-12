# GitHub: milestones, issues y PR como plan de trabajo

El trabajo de FraudGuard vive en GitHub, no en archivos sueltos del repo
(`tracker.artifactsIn: "tracker"`, lo verifica `scripts/artifacts-check.mjs`). El modelo es el
mismo de emma-desktop: **milestone = release o frente de trabajo; issue = unidad cerrable con
criterios de aceptación; PR = el cambio que la cierra**.

## La forma

```
Milestone  «v0.2.0 — Calidad del modelo verificada»
 ├─ #N   [sdd] piso-calidad — …          ← issue MADRE (label sdd:feature + feature:<nombre>)
 │   ├─ #N+1  piso-calidad · T1 — …      ← una issue por TAREA (sdd:task), hereda el milestone
 │   └─ #N+2  piso-calidad · T2 — …
 └─ #M   fix(api): …                     ← bug (plantilla bug.yml)
```

- **Ninguna issue nace sin milestone.** Lo exigen `scripts/sdd-github.mjs` (muere antes de
  tocar la red si falta `--milestone`) y `node scripts/github-plan.mjs check` (señal del gate).
- Cada issue trae `## Criterios de aceptación` con `- [ ]`: de ahí los lee
  `node scripts/task.mjs start <#issue>` (`task.criteriaCommand`) para pedir evidencia ejecutable.
- Un commit de código referencia su issue (`Refs #N`, `Closes #N`) o declara `no-issue: <motivo>`:
  lo hace cumplir `.githooks/commit-msg`.
- El PR usa `.github/pull_request_template.md` y entra a `main` sólo con el job `gate` verde.

## El plan, declarado

`.github/plan.json` declara labels, milestones e issues semilla. Así el tablero se revisa en un PR
y cualquier clon lo reconstruye.

```bash
node scripts/github-plan.mjs check   # sin red: lo corre el gate
node scripts/github-plan.mjs plan    # compara con GitHub, no escribe
node scripts/github-plan.mjs apply   # crea lo que falta (idempotente, por título)
```

| Qué valida `check` | Por qué |
|---|---|
| toda issue tiene milestone declarado | trabajo fuera del plan no se ve en ningún release |
| todo label usado (issues **y** plantillas) está declarado | GitHub descarta un label inexistente **en silencio** y crea la issue igual |
| toda issue tiene criterios con `- [ ]` | sin criterios no hay evidencia que `task.mjs` pueda re-ejecutar |
| ninguna issue abierta en un milestone cerrado | un release cerrado con trabajo pendiente miente |

## La ruta SDD en issues

```bash
# 1. borrador local (no se commitea: artifacts-check lo frena)
#    /tmp/piso-calidad/spec.md   /tmp/piso-calidad/tasks.md
node scripts/sdd-github.mjs new /tmp/piso-calidad/spec.md --milestone "v0.2.0 — Calidad del modelo verificada"
node scripts/sdd-github.mjs tasks <#madre> /tmp/piso-calidad/tasks.md
node scripts/sdd-github.mjs status
node scripts/sdd-github.mjs mirror-docs          # espeja gotchas y ADRs como issues cerradas (dry-run)
```

## Plantillas

| Plantilla | Para qué | Labels |
|---|---|---|
| `feature-sdd.yml` | superficie nueva (endpoint, variable, job) | `sdd:feature` |
| `bug.yml` | algo que existía dejó de funcionar; test rojo primero | `bug` |
| `incidente-modelo.yml` | drift, caída de métricas, decisiones erradas en producción | `incidente-modelo`, `area:modelo` |

Las issues en blanco están apagadas (`ISSUE_TEMPLATE/config.yml`): toda issue pide lo que el
arnés lee.
