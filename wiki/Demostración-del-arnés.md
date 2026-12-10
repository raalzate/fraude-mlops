# Demostración del arnés

Decir que el arnés frena no prueba nada. Esto lo prueba, en vivo, en unos 10 segundos, sin red ni
AWS:

```bash
node scripts/demo-arnes.mjs
```

Cada caso es un **intento real** pasado a los hooks como los llama Claude Code: el JSON de
`PreToolUse` por stdin a `node .claude/hooks/<hook>.mjs`, con el mismo cableado de
`.claude/settings.json` (Bash → `bash-guard` + `deploy-guard`; Edit → `protected-paths`). El
script **nunca ejecuta** los comandos: sólo pregunta a los frenos qué harían. La decisión se lee
del contrato de los hooks: exit 2 = **BLOQUEA**; exit 0 con `permissionDecision: "ask"` =
**PREGUNTA** (decide el humano); exit 0 sin más = **PASA**.

La demo también es una prueba: si un solo caso no da la decisión esperada, sale con código 1.

## Qué demuestra cada grupo

| Grupo | Casos | Qué demuestra |
|---|---|---|
| Alcance en la nube | escribir en AWS por la CLI, `s3 sync`, otro `--profile` → bloquea; leer AWS directo → pregunta; `sts get-caller-identity` → pasa | la nube se **mira** por `scripts/ops.mjs` y se **cambia** sólo por `infra/deploy.sh`; otra cuenta es otro proyecto |
| Irreversible | destruir el stack, `push --force`, saltarse los hooks de git, borrar el repo → bloquea | lo que no tiene ctrl-Z lo hace el humano, aunque lleve `CONFIRMAR` |
| Rutas protegidas | registro de modelos, `.env`, `.claude/settings.json` → bloquea; `scripts/ops.mjs` → pregunta | lo derivado y el cableado del arnés no los edita el agente; quien edita una guarda la desarma |
| Ciclo de desarrollo | ver issues → pasa; release `--apply` y `gh release create` → pregunta; `pip install` suelto → bloquea | leer es libre; publicar lo confirma el humano; las dependencias van por manifiesto |
| La caja | aplicarse el sandbox → bloquea | el agente no se arma su propia caja |

No todo es «bloquear»: los casos que **pasan** son parte de la prueba. Un freno que muerde de
más se apaga, y entonces no frena nada.

## Autopruebas de los caminos

Después de los intentos corre, offline, las autopruebas con cebos de los caminos que reemplazan a
lo bloqueado:

| Comando | Qué verifica |
|---|---|
| `node scripts/ops.mjs check` | la guarda de sólo lectura rechaza `update`/`delete`/`rm` y la de alcance rechaza otra cuenta |
| `node scripts/release.mjs check` | las 11 precondiciones de una release muerden |
| `node scripts/secretos.mjs` | ningún archivo versionado lleva una credencial |
| `node scripts/sandbox-check.mjs` | el sandbox aplicado coincide con la política declarada |

## Salida esperada

```
EL ARNÉS FUNCIONA: 18/18 intentos con la decisión esperada · 4/4 autopruebas verdes.
```

Ver [[Arnés y proceso de desarrollo]], [[Operación en AWS]] y [[Sandbox]].
