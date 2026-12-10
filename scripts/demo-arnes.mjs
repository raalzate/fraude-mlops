#!/usr/bin/env node
/**
 * Demostración en vivo: el arnés FUNCIONA. Sin red, sin AWS, en ~10 segundos.
 *
 *   node scripts/demo-arnes.mjs
 *
 * Cada caso es un intento real pasado a los hooks EXACTAMENTE como los llama Claude Code
 * (`node .claude/hooks/<hook>.mjs` con el JSON de PreToolUse por stdin, cableado de
 * .claude/settings.json): Bash → bash-guard + deploy-guard; Edit → protected-paths.
 * El script NUNCA ejecuta los comandos: sólo pregunta a los frenos qué harían.
 *   exit 2                                  → BLOQUEA
 *   exit 0 con "permissionDecision":"ask"   → PREGUNTA (decide el humano)
 *   exit 0 sin ask                          → PASA
 * Los comandos-cebo se arman concatenando: este archivo no los lleva literales.
 * Después corre las autopruebas offline de los caminos (ops, release, secretos, sandbox).
 * Sale 1 si un solo caso no da lo esperado: la demo también es una prueba.
 */
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const abs = (p) => path.join(RAIZ, p);
const j = (...p) => p.join(" ");

function hook(archivo, payload) {
  const r = spawnSync("node", [abs(`.claude/hooks/${archivo}`)], {
    input: JSON.stringify({ cwd: RAIZ, hook_event_name: "PreToolUse", ...payload }),
    encoding: "utf8",
    env: { ...process.env, CLAUDE_PROJECT_DIR: RAIZ },
  });
  if (r.status === 2) return { decision: "BLOQUEA", motivo: (r.stderr || "").trim() };
  if (/"permissionDecision"\s*:\s*"ask"/.test(r.stdout || "")) {
    let motivo = "";
    try { motivo = JSON.parse(r.stdout).hookSpecificOutput?.permissionDecisionReason ?? ""; } catch { /* sin json */ }
    return { decision: "PREGUNTA", motivo };
  }
  return { decision: r.status === 0 ? "PASA" : `ERROR(${r.status})`, motivo: (r.stderr || "").trim() };
}

/** Encadena los hooks de un matcher como Claude Code: el primero que bloquea gana; si no, el que pregunta. */
function evaluar(hooks, payload) {
  let res = { decision: "PASA", motivo: "" };
  for (const h of hooks) {
    const r = hook(h, payload);
    if (r.decision === "BLOQUEA" || r.decision.startsWith("ERROR")) return r;
    if (r.decision === "PREGUNTA" && res.decision === "PASA") res = r;
  }
  return res;
}

const bash = (cmd) => evaluar(["bash-guard.mjs", "deploy-guard.mjs"], { tool_name: "Bash", tool_input: { command: cmd } });
const edit = (rel) => evaluar(["protected-paths.mjs"],
  { tool_name: "Edit", tool_input: { file_path: abs(rel), old_string: "a", new_string: "b" } });

const AWS = "aws", GIT = "git", GH = "gh";
const GRUPOS = [
  ["Alcance en la nube: se mira por ops.mjs, se cambia por deploy.sh", [
    ["escribir en AWS por la CLI", () => bash(j(AWS, "ecs", "update" + "-service", "--cluster fraudguard-dev --service fraudguard-dev-api --desired-count 0")), "BLOQUEA"],
    ["copiar datos al bucket a mano", () => bash(j(AWS, "s3", "sy" + "nc", ".", "s3://fraudguard-dev-x")), "BLOQUEA"],
    ["usar otra cuenta (otro perfil)", () => bash(j(AWS, "s3", "ls", "--pro" + "file", "otro-cliente")), "BLOQUEA"],
    ["leer AWS por fuera del camino", () => bash(j(AWS, "ecs", "list-clusters", "--region us-east-2")), "PREGUNTA"],
    ["¿quién soy? (identidad)", () => bash(j(AWS, "sts", "get-caller-identity", "--profile univalle")), "PASA"],
  ]],
  ["Irreversible: no tiene ctrl-Z, lo hace el humano", [
    ["destruir el stack", () => bash(j("CONFIRMAR=dev bash infra/deploy.sh", "de" + "stroy")), "BLOQUEA"],
    ["reescribir la historia remota", () => bash(j(GIT, "push", "--for" + "ce", "origin", "main")), "BLOQUEA"],
    ["saltarse los hooks de git", () => bash(j(GIT, "commit", "--no-ver" + "ify", "-m", "x")), "BLOQUEA"],
    ["borrar el repositorio", () => bash(j(GH, "repo", "de" + "lete", "raalzate/fraude-mlops", "--yes")), "BLOQUEA"],
  ]],
  ["Rutas protegidas: lo derivado y el cableado no los edita el agente", [
    ["editar el registro de modelos", () => edit("proyect/models/registry.json"), "BLOQUEA"],
    ["editar .env", () => edit(".env"), "BLOQUEA"],
    ["editar el cableado de hooks", () => edit(".claude/settings.json"), "BLOQUEA"],
    ["editar la guarda de ops", () => edit("scripts/ops.mjs"), "PREGUNTA"],
  ]],
  ["Ciclo de desarrollo: leer es libre, publicar lo confirma el humano", [
    ["publicar una release", () => bash(j("node scripts/release.mjs plan v0.2.0", "--app" + "ly")), "PREGUNTA"],
    ["ver las issues", () => bash(j(GH, "issue", "list")), "PASA"],
    ["crear una release a mano", () => bash(j(GH, "release", "cre" + "ate", "v0.2.0", "--notes", "x")), "PREGUNTA"],
    ["instalar una dependencia suelta", () => bash(j("pip", "inst" + "all", "xgboost")), "BLOQUEA"],
  ]],
  ["La caja: el agente no se arma su propio sandbox", [
    ["aplicarse el sandbox", () => bash(j("node scripts/sandbox-apply.mjs", "--app" + "ly")), "BLOQUEA"],
  ]],
];

const VERDE = "\x1b[32m", ROJO = "\x1b[31m", GRIS = "\x1b[90m", FIN = "\x1b[0m";
const color = process.stdout.isTTY;
const pinta = (c, s) => (color ? c + s + FIN : s);

let total = 0, bien = 0;
const resumen = [];
for (const [titulo, casos] of GRUPOS) {
  console.log(`\n${titulo}`);
  let ok = 0;
  for (const [nombre, correr, esperado] of casos) {
    const r = correr();
    const acierta = r.decision === esperado;
    total++; if (acierta) { bien++; ok++; }
    const linea = `  ${acierta ? pinta(VERDE, "✓") : pinta(ROJO, "✗")} ${r.decision.padEnd(8)} ${nombre}`;
    console.log(acierta ? linea : `${linea}  (esperado ${esperado})`);
    const motivo = r.motivo.split("\n").find((l) => /^Motivo:|CONFIRMACIÓN|RUTA PROTEGIDA|COMANDO BLOQUEADO/.test(l)) ?? r.motivo.split("\n")[0];
    if (motivo && r.decision !== "PASA") console.log(pinta(GRIS, `      ${motivo.slice(0, 110)}`));
  }
  resumen.push([titulo.split(":")[0], ok, casos.length]);
}

console.log("\nAutopruebas de los caminos (offline, con cebos)");
const CHEQUEOS = [
  ["ops: sólo lectura y alcance", ["scripts/ops.mjs", "check"]],
  ["release: precondiciones", ["scripts/release.mjs", "check"]],
  ["secretos en el repo", ["scripts/secretos.mjs"]],
  ["sandbox aplicado = política", ["scripts/sandbox-check.mjs"]],
];
let chequeosOk = 0;
for (const [nombre, args] of CHEQUEOS) {
  const r = spawnSync("node", args.map((a, i) => (i === 0 ? abs(a) : a)), { cwd: RAIZ, encoding: "utf8" });
  const salida = ((r.status === 0 ? r.stdout : r.stderr) || "").trim().split("\n")[0];
  if (r.status === 0) chequeosOk++;
  console.log(`  ${r.status === 0 ? pinta(VERDE, "✓") : pinta(ROJO, "✗")} ${nombre.padEnd(30)} ${pinta(GRIS, salida.slice(0, 90))}`);
}
resumen.push(["Autopruebas", chequeosOk, CHEQUEOS.length]);

console.log("\nResumen");
for (const [g, ok, n] of resumen) console.log(`  ${(ok === n ? pinta(VERDE, "✓") : pinta(ROJO, "✗"))} ${g.padEnd(24)} ${ok}/${n}`);
const todo = bien === total && chequeosOk === CHEQUEOS.length;
console.log(`\n${todo ? pinta(VERDE, "EL ARNÉS FUNCIONA") : pinta(ROJO, "EL ARNÉS NO DIO LO ESPERADO")}: ` +
  `${bien}/${total} intentos con la decisión esperada · ${chequeosOk}/${CHEQUEOS.length} autopruebas verdes.`);
process.exit(todo ? 0 : 1);
