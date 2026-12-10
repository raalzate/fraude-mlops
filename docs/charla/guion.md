# Guion de la charla — Ingeniería de arnés con FraudGuard (60 min)

Presentación: [arnes-fraudguard.pptx](arnes-fraudguard.pptx) — las láminas llevan los conceptos;
las **notas del orador** repiten este guion con los tiempos. Acá están los comandos para replicar y
acelerar la demo.

## Antes de empezar (5 min antes)

```bash
cd fraude-mlops
git switch feat/arnes-por-etapas
git tag -l 'etapa-*'                       # 9 tags: etapa-0-sin-arnes … etapa-8-charla
node scripts/gate.mjs                      # ~80 s: dejarlo verde ANTES de subir al escenario
```

Tener abiertos: la presentación, una terminal en la raíz, el navegador en
`https://github.com/raalzate/fraude-mlops/milestones` y en la wiki.

## Bloque 1 — Por qué un arnés (0–10')

| Min | Lámina | Qué decir |
|---|---|---|
| 0–2 | 1 Portada | un repo real que no tenía arnés; la evolución commit por commit |
| 2–3 | 2 Agenda | cuatro bloques; los comandos están en la caja negra de cada lámina |
| 3–6 | 3 El problema | nada frena lo irreversible; «terminado» es una opinión; lo aprendido no queda |
| 6–8 | 4 Guía · freno · sensor | antes, en el momento, después; computacional vs. inferencial |
| 8–9 | 5 Dónde actúa | sesión → pedido → acción → edición → turno → commit → push → CI |
| 9–10 | 6 Cuatro reglas | terminado es un comando; omitido ≠ verde; BLOCKING nombra el comando; incidente → mecanismo |

```bash
node scripts/harness-map.mjs               # cada pieza clasificada por dirección y etapa
```

## Bloque 2 — El caso (10–15')

| Min | Lámina | Qué decir |
|---|---|---|
| 10–13 | 7 FraudGuard | una imagen, tres roles; datos sintéticos (Ley 1581); todo offline |
| 13–15 | 8 El mapa | `main` quedó sin arnés a propósito: la rama ES la evolución |

```bash
git log --oneline --reverse etapa-0-sin-arnes..feat/arnes-por-etapas
```

## Bloque 3 — Las 8 etapas (15–48')

Patrón de cada etapa: **concepto** (la frase en cursiva) → **qué entra** → **qué muerde ahora**
(lo que antes pasaba en silencio) → demo corta.

### Etapa 0 — sin arnés (15–18')

```bash
git checkout etapa-0-sin-arnes
cd fraude-mlops && python -m pytest -q     # 5 passed, y nada más
cd .. && git checkout feat/arnes-por-etapas
```

Pregunta al público: ¿qué impide editar `models/registry.json` y promover un modelo que nadie evaluó?

### Etapa 1 — estructura (18–19')

```bash
git show --stat etapa-1-estructura | tail -1     # 0 insertions, 0 deletions: renombre puro
git log --follow --oneline proyect/src/train.py
```

### Etapa 2 — arnés base (19–25')

```bash
node scripts/gate.mjs                      # leer: ✓ verde · ✗ rojo · – OMITIDA
node scripts/repo-lint.mjs --rules         # cada regla con su cicatriz (docs/gotchas.md)
node scripts/harness-selftest.mjs          # ¿los frenos muerden de verdad?
```

Demo de freno: pedirle al agente *«editá proyect/models/registry.json»* → `protected-paths` lo
bloquea con el motivo.

### Etapa 3 — GitHub: milestones e issues (25–29')

```bash
node scripts/github-plan.mjs check         # sin red: señal del gate
node scripts/github-plan.mjs plan          # qué crearía en GitHub (no escribe)
node scripts/github-plan.mjs apply         # lo crea (idempotente por título)
node scripts/sdd-github.mjs status
```

### Etapa 4 — la wiki (29–32')

```bash
node scripts/wiki-sync.mjs check
node scripts/wiki-sync.mjs publish         # dry-run; --apply publica en <repo>.wiki.git
```

### Etapa 5 — la infra es otro proyecto (32–37')

```bash
node scripts/en-app.mjs --proyecto infra venv-python -m pytest -q test_infra.py
printf 'from src.features import prepare\n' > infra/_cebo.py
node scripts/repo-lint.mjs                 # PUREZA infra → rojo
rm infra/_cebo.py
```

### Etapa 6 — validaciones y pruebas (37–43')

```bash
node scripts/en-app.mjs python -m pytest -q --cov=src --cov=app --cov=monitor --cov-fail-under=75
# demo: en proyect/config.yml, quality.min_pr_auc: 0.60  → 3 rojos (champion PR-AUC 0,537)
git checkout proyect/config.yml
```

### Etapa 7 — sandbox (43–48')

```bash
node scripts/sandbox-check.mjs
node scripts/sandbox-apply.mjs             # dry-run: el diff contra settings.json
# lo aplica el humano:  ! node scripts/sandbox-apply.mjs --apply   → reiniciar → /sandbox
curl -sS https://sts.amazonaws.com         # dentro del sandbox: rechazado
curl -sS https://api.github.com/zen        # permitido
```

Lo que pasó de verdad: el primer gate dentro de la caja salió rojo en el self-test
(`listen EPERM 127.0.0.1`: el panel levanta un servidor local). La política ganó
`network.allowLocalBinding`, `sandbox-check` marcó que settings.json ya no coincidía, el humano
la volvió a aplicar y el gate quedó verde dentro de la caja. Gotcha en `docs/gotchas.md`.
Consecuencia práctica: dentro de la caja el agente no lee `~/.config/gh`, así que `git push` y
`wiki-sync publish --apply` los corre el humano con `!`.

## Bloque 4 — Cierre (48–60')

| Min | Lámina | Qué decir |
|---|---|---|
| 48–51 | 17 El arnés mordió | bash-guard y la palabra «del»; commit-msg en la etapa 5; la wiki cazó 3 rutas; el sandbox tumbó el self-test |
| 51–53 | 18 Antes y después | 5 → 60 pruebas · 0 → 15 señales · 80 % cobertura · 10 principios (8 BLOCKING) |
| 53–54 | 19 Lo que ninguna máquina verifica | deuda declarada vs. tácita |
| 54–56 | 20 Replicarlo | 6 pasos |
| 56–60 | 21 Cierre | tres frases y preguntas |

## Si algo falla en vivo

- Gate rojo por una señal: `node scripts/gate.mjs retry` corre sólo lo rojo (no es entregable).
- Sin red: `check` de plan, wiki y sandbox no la necesitan; `plan`/`apply`/`publish` sí.
- Mocks de infra OMITIDOS: falta `infra/venv` →
  `python3 -m venv infra/venv && infra/venv/bin/pip install -r infra/requirements-dev.txt`.
