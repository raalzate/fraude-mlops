# Sandbox

Los hooks frenan comandos **conocidos**, por patrón: `deploy.sh destroy`, `git push --force`,
`pip install` suelto. Lo **desconocido** pasa: un script que escribe fuera del repo, una librería
que llama a un host cualquiera, un `cat ~/.aws/credentials` disfrazado. El sandbox cambia la
pregunta de "¿este comando está en la lista negra?" a "¿esto está dentro de la caja?".

| Capa | Qué frena | Cómo |
|---|---|---|
| Hooks (`.claude/hooks/`) | comandos y ediciones conocidos | patrón → exit 2 |
| Sandbox de Claude Code | escritura fuera del repo, red a hosts no declarados, lectura de credenciales | Seatbelt (macOS) / bubblewrap (Linux) |
| Devcontainer | todo lo anterior, para el agente **desatendido** | contenedor sin root + firewall `iptables` con allowlist |

## Una política, dos puntos de aplicación

La política vive en `.claude/sandbox.policy.json`:

- red sólo a GitHub, PyPI y npm — **sin AWS**: desplegar es del humano (P7), y en la caja es físico;
- `failIfUnavailable: true` y `allowUnsandboxedCommands: false`: sin sandbox no se corre, y no hay escape;
- `denyRead` de `~/.aws`, `~/.ssh`, `~/.config/gh`, `~/.pulumi`.

Se aplica en:

1. **Claude Code** — bloque `sandbox` de `.claude/settings.json`. Lo escribe **el humano**:
   `! node scripts/sandbox-apply.mjs --apply`. El agente no puede (ruta protegida + `bash.deny`): un
   agente que se configura su propia caja no está en una caja.
2. **Devcontainer** — `.devcontainer/` con `init-firewall.sh` (política DROP + `allowlist.txt`), usuario
   `agente` sin root y sin montar credenciales del host. Para correr `claude -p` en ciclos largos.

`node scripts/sandbox-check.mjs` (señal del gate) falla si la política es laxa (comodines, AWS,
escape), si `settings.json` no la tiene aplicada tal cual, o si el devcontainer se desvía.

## Probarlo

```bash
node scripts/sandbox-apply.mjs            # dry-run: el diff contra settings.json
# en Claude Code, después de aplicar:  /sandbox
curl -sS https://sts.amazonaws.com        # dentro del sandbox: rechazado
curl -sS https://api.github.com/zen       # permitido
```

Ver [[Arnés y proceso de desarrollo]].
