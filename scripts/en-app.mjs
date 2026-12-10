#!/usr/bin/env node
/**
 * Corre un comando DENTRO del proyecto Python (`proyect/`), sin shell.
 *
 *   node scripts/en-app.mjs ruff check .
 *   node scripts/en-app.mjs python -m pytest -q
 *   node scripts/en-app.mjs --proyecto infra venv-python -m pytest -q test_infra.py
 *
 * Por qué existe: el gate lanza cada señal desde la raíz del repo y sin shell (portable a
 * Windows), pero el código vive en `proyect/` y sus tests leen `config.yml` y `data/`
 * con rutas relativas. Este envoltorio fija el directorio y resuelve el intérprete:
 *   - `python`       → python3 (o python en Windows)
 *   - `venv-python`  → el intérprete del venv local del directorio (`venv/` o `.venv/`)
 * Sale con el mismo código que el comando: el gate juzga por el exit code.
 */
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = path.resolve(fileURLToPath(new URL("..", import.meta.url)));
const APP = path.join(RAIZ, "proyect");
const WIN = process.platform === "win32";

let args = process.argv.slice(2);
let cwd = APP;
// El repo tiene DOS proyectos (la app en `proyect/` y la IaC en `infra/`): `--proyecto <dir>`
// fija el directorio relativo a la raíz; sin él, el default sigue siendo la app.
if (args[0] === "--proyecto") {
  cwd = path.join(RAIZ, args[1] ?? "");
  args = args.slice(2);
} else if (args[0] === "--dir") {
  cwd = path.join(APP, args[1] ?? "");
  args = args.slice(2);
}
if (args.length === 0) {
  console.error("uso: node scripts/en-app.mjs [--dir <subdir>] <comando> [args…]");
  process.exit(2);
}

let [cmd, ...resto] = args;
const venvDe = (dir) =>
  ["venv", ".venv"].map((d) => path.join(dir, d, WIN ? "Scripts/python.exe" : "bin/python")).find((c) => fs.existsSync(c));
// `python` prefiere el venv del proyecto (`.venv/` con requirements-dev.txt): con el python del
// sistema, las versiones no son las de la imagen ni las de CI (el modelo se serializó con
// scikit-learn 1.9.1 y el sistema traía 1.7.2: InconsistentVersionWarning en cada corrida).
if (cmd === "python") cmd = venvDe(cwd) ?? (WIN ? "python" : "python3");
if (cmd === "venv-python") {
  const candidatos = ["venv", ".venv"].map((d) =>
    path.join(cwd, d, WIN ? "Scripts/python.exe" : "bin/python"),
  );
  cmd = candidatos.find((c) => fs.existsSync(c));
  if (!cmd) {
    console.error(`en-app: no hay venv en ${cwd} (venv/ o .venv/)`);
    process.exit(1);
  }
}

const r = spawnSync(cmd, resto, { cwd, stdio: "inherit", windowsHide: true });
if (r.error) {
  console.error(`en-app: no se pudo ejecutar \`${cmd}\`: ${r.error.message}`);
  process.exit(127);
}
process.exit(r.status ?? 1);
