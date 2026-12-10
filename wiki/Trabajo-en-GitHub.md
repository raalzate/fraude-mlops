# Trabajo en GitHub

**Milestone = release o frente de trabajo · issue = unidad cerrable con criterios · PR = el cambio
que la cierra.** Es el mismo modelo de emma-desktop.

## Milestones

| Milestone | Qué entra |
|---|---|
| v0.1.0 — Prototipo Taller 3 | API, entrenamiento, drift y despliegue (cerrado) |
| Arnés — de código sin arnés a código con arnés | las etapas de instalación del arnés |
| Documentación — wiki y README | esta wiki |
| v0.2.0 — Calidad del modelo verificada | pisos de métricas, contrato de la API, cobertura |
| v0.3.0 — Drift con tráfico real | PSI sobre el log de predicciones |

Todos están declarados en `.github/plan.json`, junto con los labels y las issues semilla.

## Reglas

- **Ninguna issue sin milestone.** `node scripts/github-plan.mjs check` (en el gate) y
  `scripts/sdd-github.mjs` (al crear) la hacen cumplir.
- Toda issue trae `## Criterios de aceptación` con `- [ ]`; `node scripts/task.mjs start <#N>` los
  convierte en evidencia ejecutable.
- Todo commit de código referencia su issue (`Closes #N`) o declara `no-issue: <motivo>`
  (hook `commit-msg`).
- A `main` sólo se entra por PR con el job `gate` verde (hook `pre-push` + protección de rama).

## Comandos

```bash
node scripts/github-plan.mjs plan      # qué falta crear en GitHub (no escribe)
node scripts/github-plan.mjs apply     # lo crea
node scripts/sdd-github.mjs new <spec.md> --milestone "<título>"
node scripts/sdd-github.mjs status
```

## Releases

Una versión es un milestone `vX.Y.Z — …` **cerrado**. `scripts/release.mjs` es el camino:

```bash
node scripts/release.mjs estado                 # milestones (cerradas/abiertas), issues, tags v*
node scripts/release.mjs plan v0.2.0            # precondiciones + notas, sin escribir nada
node scripts/release.mjs plan v0.2.0 --apply    # lo confirma el humano (bash.ask)
```

Precondiciones que `plan` exige y `--apply` no salta (cada una con su cebo en la señal
`release: convención y precondiciones` del gate):

1. semver, mayor que el último tag `v*`, y sin repetir;
2. el milestone existe y no tiene issues abiertas: el alcance planeado está terminado;
3. desde `main`, con el árbol limpio;
4. el último gate **completo** fue verde sobre **este** HEAD (`.git/harness-gate.json`).

`--apply` crea el tag anotado, lo empuja, publica la GitHub Release con las issues cerradas del
milestone como notas y cierra el milestone. gh necesita credenciales: dentro del sandbox lo corre
el humano con `!`.

## El ciclo completo

```
issue con criterios (milestone) → rama → commits #N → gate verde → PR → CI (mismo gate)
  → merge a main → release.mjs plan → --apply (humano) → deploy.sh preview → CONFIRMAR=dev (humano)
  → ops.mjs salud / logs / costos
```

Detalle: `docs/github.md`.
