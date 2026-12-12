# Guion de la charla — Ingeniería de arnés con FraudGuard (60 min)

Presentación: [arnes-fraudguard.pptx](arnes-fraudguard.pptx) — 29 láminas. Las láminas llevan los
conceptos; las **notas del orador** repiten este guion con los tiempos. Acá están los comandos para
replicar y acelerar la demo.

## Antes de empezar (5 min antes)

```bash
cd fraude-mlops
git switch feat/arnes-por-etapas
git tag -l 'etapa-*'                       # 15 etapas: etapa-0-sin-arnes … etapa-14
node scripts/gate.mjs                      # ~90 s: dejarlo verde ANTES de subir al escenario
node scripts/demo-arnes.mjs                # ensayar la demo final (< 2 min)
```

Tener abiertos: la presentación, una terminal en la raíz, el navegador en
`https://github.com/raalzate/fraude-mlops/milestones` y en la wiki.

## Bloque 1 — Por qué un arnés (0–10')

| Min | Lámina | Qué decir |
|---|---|---|
| 0–2 | 1 Portada | un repo real que no tenía arnés; la evolución commit por commit |
| 2–3 | 2 Agenda | cuatro bloques; los comandos están en la caja negra de cada lámina |
| 3–5 | 3 El problema | nada frena lo irreversible; «terminado» es una opinión; lo aprendido no queda |
| 5–7 | 4 Guía · freno · sensor | antes, en el momento, después; computacional vs. inferencial |
| 7–8 | 5 Dónde actúa | sesión → pedido → acción → edición → turno → commit → push → CI |
| 8–10 | 6 Cuatro reglas | terminado es un comando; omitido ≠ verde; BLOCKING nombra el comando; incidente → mecanismo |

## Bloque 2 — El caso (10–12')

| Min | Lámina | Qué decir |
|---|---|---|
| 10–11 | 7 FraudGuard | una imagen, tres roles; datos sintéticos (Ley 1581); todo offline |
| 11–12 | 8 El mapa | 15 etapas en dos filas: 0–8 el arnés con caja; 9–14 operar de verdad |

```bash
git log --oneline --reverse etapa-0-sin-arnes..feat/arnes-por-etapas
```

## Bloque 3 — Las etapas (12–48')

Patrón de cada etapa: **concepto** → **qué entra** → **qué muerde ahora** → demo corta. Las etapas
0–8 van rápidas (son la base); el tiempo fuerte va a 9–14.

| Min | Etapa | Demo |
|---|---|---|
| 12–13 | 0 sin arnés | `git checkout etapa-0-sin-arnes` → 5 pruebas y nada más |
| 13–14 | 1 estructura | `git show --stat etapa-1-estructura \| tail -1` → renombre puro |
| 14–18 | 2 arnés base | `node scripts/gate.mjs` · pedirle al agente que edite el registro de modelos → bloqueado |
| 18–20 | 3 GitHub | `node scripts/github-plan.mjs check` |
| 20–22 | 4 wiki | `node scripts/wiki-sync.mjs check` |
| 22–25 | 5 infra aparte | cebo de PUREZA en infra/ → `node scripts/repo-lint.mjs` rojo |
| 25–28 | 6 validaciones | subir `quality.min_pr_auc` a 0.60 → 3 rojos → `git checkout proyect/config.yml` |
| 28–31 | 7 sandbox | `node scripts/sandbox-check.mjs`; la caja la aplica el humano |
| 31–34 | 9 IaC | pruebas de `deploy.sh` con comandos falsos: sin `CONFIRMAR` no hay `--yes` |
| 34–37 | 10 operación | `node scripts/ops.mjs check`; `! node scripts/ops.mjs salud` |
| 37–40 | 11 releases | `node scripts/release.mjs check`; `! node scripts/release.mjs estado` |
| 40–43 | 12 seguridad | `node scripts/secretos.mjs`; bandit; pruebas de seguridad de la IaC |
| 43–45 | 13 FinOps | `! node scripts/ops.mjs costos`; prueba del tag de costo |
| 45–48 | 14 demostración | `node scripts/demo-arnes.mjs` en vivo |

### Etapa 9 — IaC con buenas prácticas

Nació del deploy real que falló hoy: sin Docker en el Mac y con un asset del estado atado a una ruta
de CloudShell.

```bash
bash infra/deploy.sh preview                                  # sólo el plan, con --refresh (deriva)
# lo corre el humano:
#   ! CONFIRMAR=dev AWS_PROFILE=univalle bash infra/deploy.sh    aplica
#   ! CONFIRMAR=dev AWS_PROFILE=univalle bash infra/deploy.sh destroy
node scripts/en-app.mjs --proyecto infra venv-python -m pytest -q test_infra.py
```

### Etapa 10 — operación con alcance

```bash
node scripts/ops.mjs check                 # guardas con cebos, sin red (señal del gate)
# con credenciales (el humano, con !):
#   ! node scripts/ops.mjs infra           recursos con Project=FraudGuard
#   ! node scripts/ops.mjs salud           tareas ECS y targets del ALB
#   ! node scripts/ops.mjs logs --desde 1h --filtro ERROR
#   ! node scripts/ops.mjs costos          gasto del mes y pronóstico
```

Tres guardas: sólo lectura, sólo la cuenta del proyecto, sólo lo etiquetado. Frenos: escribir en AWS
por la CLI, otro `--profile`, borrar el repo en GitHub → bloqueados; leer AWS directo o escribir en
GitHub → preguntan.

### Etapa 11 — issues y releases

```bash
node scripts/release.mjs check             # 11 cebos de precondiciones, sin red
#   ! node scripts/release.mjs estado
#   ! node scripts/release.mjs plan v0.2.0            precondiciones + notas
#   ! node scripts/release.mjs plan v0.2.0 --apply    tag + GitHub Release + milestone cerrado
```

Ciclo completo: issue → rama → commits `#N` → gate → PR → CI → `main` → release → `deploy.sh preview`
→ `CONFIRMAR` → `ops.mjs salud / logs / costos`.

### Etapa 12 — calidad y seguridad

```bash
node scripts/secretos.mjs
node scripts/en-app.mjs python -m bandit -q -r src app monitor -ll
node scripts/en-app.mjs python -m pip_audit --cache-dir .cache/pip-audit
```

### Etapa 13 — FinOps

Presupuesto mensual como código, tag de costo obligatorio (probado en los mocks), `ops.mjs costos`.

### Etapa 14 — demostración

```bash
node scripts/demo-arnes.mjs                # intentos reales contra los hooks: BLOQUEA / PREGUNTA / PASA
node scripts/harness-selftest.mjs          # la versión larga, si hace falta
```

## Bloque 4 — Cierre (48–60')

| Min | Lámina | Qué decir |
|---|---|---|
| 48–50 | El arnés mordió de verdad | bash-guard y «del»; el freno de AWS bloqueó al agente que probaba las reglas; el clasificador no dejó relajar TLS; mínimo privilegio con Condition (se ajustó la prueba); sandbox EPERM; el deploy real → etapa 9 |
| 50–51 | Límites declarados | agente: lee, propone, dry-run · humano: credenciales, aplicar, destruir, publicar |
| 51–52 | Antes y después | 5 → 74 pruebas · 0 → 20 señales · 80 % cobertura · 15 etapas |
| 52–53 | Lo que ninguna máquina verifica | deuda declarada vs. tácita |
| 53–55 | Replicarlo | 6 pasos |
| 55–60 | Cierre | tres frases y preguntas |

## Si algo falla en vivo

- Gate rojo por una señal: `node scripts/gate.mjs retry` corre sólo lo rojo (no es entregable).
- Sin red: los `check` (plan, wiki, sandbox, ops, release, secretos) no la necesitan.
- Dentro del sandbox, gh y aws no tienen credenciales: esos comandos los corre el humano con `!`.
- Mocks de infra OMITIDOS: falta `infra/venv` →
  `python3 -m venv infra/venv && infra/venv/bin/pip install -r infra/requirements-dev.txt`.
- Después de la charla, destruir el stack (el humano): `! CONFIRMAR=dev AWS_PROFILE=univalle bash infra/deploy.sh destroy`.
