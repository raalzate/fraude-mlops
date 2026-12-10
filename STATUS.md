# STATUS — estado verificado

Lo imprime el hook `SessionStart`. Sirve para no releer el repo entero para responder
"¿esto anda?". Se actualiza cuando cambia el veredicto, no en cada commit. **Sólo va lo verificado
con un comando**; lo que se supone va en "deuda conocida".

- **Fecha del último gate completo:** 2026-12-10
- **Rama:** `main`
- **Veredicto:** VERDE con 3 señales OMITIDAS (`node scripts/gate.mjs`)

## Señales

| Señal | Comando | Resultado |
|---|---|---|
| Self-test del arnés | `node scripts/harness-selftest.mjs` | verde — cada regla del config (incl. 3 `sample` propios) muerde |
| Link-check de docs | `node scripts/docs-linkcheck.mjs` | verde |
| Lint de convenciones | `node scripts/repo-lint.mjs` | verde — PUREZA, DEPS, FUENTEUNICA, 3 INVARIANTE, 2 PATRON, INCIDENTE |
| Artefactos | `node scripts/artifacts-check.mjs` | verde — el trabajo vive en GitHub Issues |
| Plan de GitHub | `node scripts/github-plan.mjs check` | verde — 12 labels, 5 milestones, 7 issues, todas con milestone |
| Wiki | `node scripts/wiki-sync.mjs check` | verde — 13 páginas, sin huérfanas ni rutas rotas |
| Sandbox | `node scripts/sandbox-check.mjs` | verde — política aplicada en Claude Code y devcontainer alineado |
| ops: sólo lectura y alcance | `node scripts/ops.mjs check` | verde — guardas de sólo lectura, cuenta y tag muerden con cebos |
| release | `node scripts/release.mjs check` | verde — 11 precondiciones muerden |
| secretos | `node scripts/secretos.mjs` | verde — archivos versionados sin credenciales |
| bandit (SAST) | `node scripts/en-app.mjs python -m bandit -q -r src app monitor -ll` | verde |
| pip-audit | `node scripts/en-app.mjs python -m pip_audit --cache-dir .cache/pip-audit` | verde — tras actualizar pip 25.2 → 26.3.1 (6 vulnerabilidades) |
| Costo del arnés | `node scripts/hooks-timing.mjs` | verde — bajo presupuesto de 400 ms |
| ruff | `node scripts/en-app.mjs ruff check .` | verde |
| pytest + cobertura | `node scripts/en-app.mjs python -m pytest -q --cov=src --cov=app --cov=monitor --cov-fail-under=75` | verde — 56 pruebas, cobertura 80 %, champion sobre el piso de calidad |
| infra: ruff | `node scripts/en-app.mjs --proyecto infra ruff check .` | verde |
| infra: pulumi mocks | `node scripts/en-app.mjs --proyecto infra venv-python -m pytest -q test_infra.py` | verde — 18 pruebas (contrato, deploy.sh, seguridad y FinOps de la IaC) |
| tarea declarada | `node scripts/task.mjs verify` | OMITIDA — sin tarea activa |
| índice del código | `codegraph status` | OMITIDA — codegraph sin instalar |

Pre-commit instalado: sí (`core.hooksPath=.githooks`). CI corre el mismo gate: sí
(`.github/workflows/ci.yml`, Python 3.13 + `requirements-dev.txt`); barrido de deriva semanal en
`.github/workflows/drift.yml`.

## Deuda conocida

- Los mocks de infra necesitan `infra/venv`: `python3 -m venv infra/venv && infra/venv/bin/pip install -r infra/requirements-dev.txt`
  (CI lo crea en el job `gate`).
- **Sin tipos**: no hay `mypy` en el gate. Candidato: `node scripts/en-app.mjs python -m mypy src app monitor`.
- Las señales de la app usan `proyect/.venv` si existe (`python3 -m venv proyect/.venv &&
  proyect/.venv/bin/pip install -r proyect/requirements-dev.txt`); sin él, el python del sistema
  puede traer otra versión de scikit-learn que la del modelo serializado (1.9.1).
- `proyect/README.md` está fuera del link-check (`docs.ignoreFiles`): cita rutas relativas a
  `proyect/` y el chequeo resuelve desde la raíz.
- `singleSource.UMBRALES.allow`: `proyect/app/main.py` y `proyect/src/train.py`, los dos
  lectores legítimos de los umbrales. Sólo puede achicarse.
- Protección de rama `main` en GitHub (gate como check requerido): sin verificar.
- `/harness-audit`: sin correr todavía; nivel de madurez sin anotar.
