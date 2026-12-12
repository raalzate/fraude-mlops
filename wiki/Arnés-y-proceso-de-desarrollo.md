# Arnés y proceso de desarrollo

> Un **arnés** es todo lo que rodea al agente para que su trabajo sea verificable: lo que lo
> **guía** antes de actuar, lo que lo **frena** cuando va a romper algo y lo que **mide** lo que hizo.
> Sin arnés, la calidad depende de que el agente (o el humano) se acuerde. Con arnés, depende de un
> comando que falla.

## Las piezas

| Pieza | Dónde | Dirección |
|---|---|---|
| Constitución (9 principios, BLOCKING o REVIEW) | `CONSTITUTION.md` | guía |
| Instrucciones del agente | `CLAUDE.md` | guía |
| Gate único | `node scripts/gate.mjs` | sensor |
| Hooks de Claude Code | `.claude/hooks/` | guía · freno · sensor |
| Hooks de git (pre-commit, commit-msg, pre-push) | `.githooks/` | freno |
| Reglas del repo (PUREZA, DEPS, FUENTEUNICA, INVARIANTE, PATRON) | `.claude/harness.config.json` | freno |
| Subagentes (reviewer, gate-runner, explorer, coder) | `.claude/agents/` | sensor |
| CI que corre el **mismo** gate | `.github/workflows/ci.yml` | sensor |
| Incidentes → reglas | `docs/gotchas.md` + `/lesson` | ciclo |

## Las tres reglas que lo sostienen

1. **Nada se entrega sin gate verde.** Una señal omitida no es verde; el modo `fast` no es entregable.
2. **Un principio BLOCKING nombra el comando que falla.** Si no se puede nombrar, es REVIEW.
3. **Cada incidente deja infraestructura**: test > hook/lint > comando > markdown.

## La evolución, etapa por etapa

Cada etapa es un commit con su tag (`git checkout etapa-N-…`):

| Tag | Etapa |
|---|---|
| `etapa-0-sin-arnes` | el código tal como se entregó en el taller |
| `etapa-1-estructura` | el código pasa a `proyect/`; la raíz es del arnés |
| `etapa-2-arnes-base` | constitución, gate, hooks, CI |
| `etapa-3-github` | milestones, labels e issues como plan verificado |
| `etapa-4-wiki` | esta wiki, versionada en `wiki/` y verificada por el gate |
| `etapa-5-infra-proyecto` | la IaC pasa a ser un proyecto propio (`infra/`), con su señal y su PUREZA |
| `etapa-6-validaciones` | pruebas por capa, piso de calidad del modelo, cobertura ≥ 75 % ([[Validaciones y pruebas]]) |
| `etapa-7-sandbox` | el agente trabaja en una caja: sandbox de Claude Code + devcontainer con firewall ([[Sandbox]]) |

El detalle de cada señal y cada hook: `docs/arnes.md`. Ver [[Trabajo en GitHub]] y [[Estado del proyecto]].
