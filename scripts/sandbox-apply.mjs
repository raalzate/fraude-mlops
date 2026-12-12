#!/usr/bin/env node
/**
 * Aplica `.claude/sandbox.policy.json` al bloque `sandbox` de `.claude/settings.json`.
 *
 *   node scripts/sandbox-apply.mjs           # dry-run: muestra qué cambiaría
 *   node scripts/sandbox-apply.mjs --apply   # escribe settings.json (LO CORRE EL HUMANO)
 *
 * Lo corre el humano, no el agente: settings.json es el cableado del arnés y está protegido
 * (`protectedPaths` + `permissions.deny`). Un agente que se configura su propia caja no está en
 * una caja. Sólo toca la clave `sandbox`; el resto de settings.json queda igual.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = path.resolve(fileURLToPath(new URL("..", import.meta.url)));
const SETTINGS = path.join(RAIZ, ".claude", "settings.json");
const politica = JSON.parse(fs.readFileSync(path.join(RAIZ, ".claude", "sandbox.policy.json"), "utf8")).sandbox;
const settings = JSON.parse(fs.readFileSync(SETTINGS, "utf8"));

const antes = JSON.stringify(settings.sandbox ?? null, null, 2);
const despues = JSON.stringify(politica, null, 2);
if (antes === despues) {
  console.log("sandbox-apply: settings.json ya tiene la política aplicada.");
  process.exit(0);
}
console.log("settings.json → sandbox\n--- actual\n" + antes + "\n+++ política\n" + despues);
if (!process.argv.includes("--apply")) {
  console.log("\nDry-run. Para aplicarlo (humano): node scripts/sandbox-apply.mjs --apply");
  process.exit(0);
}
// Insertar `sandbox` después de `hooks` conserva el orden legible del archivo.
const salida = {};
for (const [k, v] of Object.entries(settings)) {
  if (k === "sandbox") continue;
  salida[k] = v;
  if (k === "hooks") salida.sandbox = politica;
}
if (!("sandbox" in salida)) salida.sandbox = politica;
fs.writeFileSync(SETTINGS, JSON.stringify(salida, null, 2) + "\n");
console.log("\nsandbox-apply: aplicado. Reiniciá la sesión de Claude Code y corré `/sandbox` para verlo activo.");
