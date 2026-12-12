# ADR 0001 — La infraestructura como código es un proyecto propio en `infra/`

- **Fecha:** 2026-12-10
- **Estado:** aceptado
- **Contexto previo:** `docs/multi-proyecto.md` (forma 1: monorepo, un config, un gate)

## Contexto

Pulumi vivía en `proyect/infra/`, dentro del proyecto Python de la app. Hechos:

- Las dependencias de Pulumi (`pulumi`, `pulumi-aws`, `pulumi-docker`) son ~300 MB y no deben
  entrar a la imagen; sólo las separaba una lista (`forbiddenDeps`), no la estructura.
- Nada impedía que `__main__.py` importara `src/` (y con eso sklearn y pandas en el `pulumi up`).
- `deploy.sh` y `run_job.sh` operan la infraestructura pero vivían en la app.
- Los mocks de Pulumi salían **OMITIDOS** en todas las máquinas menos CloudShell: nadie creaba el venv.

## Decisión

El repo tiene **dos proyectos y un gate**: la app en `proyect/` y la IaC en `infra/` (con
`deploy.sh`, `infra/scripts/run_job.sh`, `requirements.txt`, `requirements-dev.txt` y `test_infra.py`).

- El **contrato** entre ellos es el directorio de la app (`Dockerfile`, `data/`, `models/`), nunca
  el código. `infra/__main__.py` lo resuelve con `appDir` (config de Pulumi) y por defecto `../proyect`.
- La regla **PUREZA** `infra` prohíbe importar `src`, `app`, `monitor`, sklearn y pandas desde la IaC.
- El gate tiene una señal por proyecto y herramienta (`infra: ruff`, `infra: pulumi mocks`) y CI crea
  `infra/venv` para que los mocks dejen de estar omitidos.
- `test_contrato_entre_proyectos` falla si la app se mueve o pierde el Dockerfile.

## Alternativas consideradas

- **Dos repos.** Un gate por repo y versionado independiente. No: la app y la infra se despliegan
  juntas (Pulumi construye la imagen), así que "entregable" es uno solo (ver `docs/multi-proyecto.md`).
- **Dejarla dentro de `proyect/`.** Funciona, pero la separación depende de disciplina: es
  justamente lo que el arnés reemplaza por un comando que falla.

## Consecuencias

- Más fácil: cambiar la infra sin tocar la app (y al revés) con el radio de impacto visible.
- Más difícil: un comando más por proyecto; `node scripts/en-app.mjs --proyecto infra` para las señales.
- Si un día la app vive en otro repo, la infra sólo necesita `pulumi config set appDir <ruta>`.
