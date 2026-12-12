#!/usr/bin/env node
/**
 * ¿El agente trabaja dentro de una caja, y la caja es la declarada?
 *
 *   node scripts/sandbox-check.mjs     # SIN red — señal del gate
 *
 * La política vive en `.claude/sandbox.policy.json` y se aplica en dos puntos:
 *   1. el sandbox de Claude Code (bloque `sandbox` de `.claude/settings.json`), que el agente
 *      NO puede escribir: lo aplica el humano con `node scripts/sandbox-apply.mjs --apply`;
 *   2. el firewall del devcontainer (`.devcontainer/allowlist.txt` + `init-firewall.sh`).
 *
 * Falla si la política es laxa (comodines, AWS, escape a "sin sandbox", credenciales legibles),
 * si settings.json no la tiene aplicada tal cual, o si el devcontainer se desvía de ella.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = path.resolve(fileURLToPath(new URL("..", import.meta.url)));
const leer = (p) => fs.readFileSync(path.join(RAIZ, p), "utf8");
const existe = (p) => fs.existsSync(path.join(RAIZ, p));

const CREDENCIALES = ["~/.aws", "~/.ssh"];
const PROHIBIDOS = [/amazonaws\.com$/, /^\*/, /^\*\./];

/** Política laxa: lo que vuelve a la caja una caja abierta. */
export function revisarPolitica(sb) {
  const e = [];
  if (sb?.enabled !== true) e.push("sandbox.enabled tiene que ser true");
  if (sb?.failIfUnavailable !== true) e.push("sandbox.failIfUnavailable: sin sandbox disponible, NO correr sin él");
  if (sb?.allowUnsandboxedCommands !== false) e.push("sandbox.allowUnsandboxedCommands tiene que ser false (sin escape)");
  if ((sb?.excludedCommands ?? []).length) e.push(`sandbox.excludedCommands abre agujeros: ${sb.excludedCommands.join(", ")}`);
  const dominios = sb?.network?.allowedDomains ?? [];
  if (!dominios.length) e.push("sandbox.network.allowedDomains vacío: declará a dónde sale el agente");
  for (const d of dominios) if (PROHIBIDOS.some((r) => r.test(d))) e.push(`dominio no permitido en la allowlist: ${d}`);
  const denyRead = sb?.filesystem?.denyRead ?? [];
  for (const c of CREDENCIALES) if (!denyRead.includes(c)) e.push(`sandbox.filesystem.denyRead tiene que incluir ${c}`);
  return e;
}

const hosts = (txt) => txt.split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));

export function verificar() {
  const errores = [];
  const politica = JSON.parse(leer(".claude/sandbox.policy.json")).sandbox;
  errores.push(...revisarPolitica(politica).map((m) => `política: ${m}`));

  // 1. Aplicada en Claude Code, tal cual.
  const settings = JSON.parse(leer(".claude/settings.json"));
  if (!settings.sandbox) {
    errores.push("settings.json sin bloque `sandbox`: lo aplica el HUMANO → node scripts/sandbox-apply.mjs --apply");
  } else if (JSON.stringify(settings.sandbox) !== JSON.stringify(politica)) {
    errores.push("settings.json → sandbox difiere de .claude/sandbox.policy.json: node scripts/sandbox-apply.mjs (muestra el diff)");
  }
  const deny = settings.permissions?.deny ?? [];
  if (!deny.some((r) => /^Read\(.*\.env\)$/.test(r))) errores.push("settings.json → permissions.deny sin Read(.env)");

  // 2. El devcontainer: misma allowlist (más lo que el CLI necesita), sin root, sin credenciales montadas.
  for (const f of [".devcontainer/devcontainer.json", ".devcontainer/Dockerfile", ".devcontainer/allowlist.txt", ".devcontainer/init-firewall.sh"])
    if (!existe(f)) errores.push(`falta ${f}`);
  if (!errores.some((e) => e.startsWith("falta .devcontainer"))) {
    const lista = hosts(leer(".devcontainer/allowlist.txt"));
    for (const h of lista) if (PROHIBIDOS.some((r) => r.test(h))) errores.push(`devcontainer: host no permitido ${h}`);
    for (const d of politica.network.allowedDomains)
      if (!lista.includes(d)) errores.push(`devcontainer: ${d} está en la política y no en allowlist.txt (los dos puntos divergen)`);
    const dc = JSON.parse(leer(".devcontainer/devcontainer.json"));
    if (!dc.remoteUser || dc.remoteUser === "root") errores.push("devcontainer: remoteUser no puede ser root");
    if (!/init-firewall\.sh/.test(dc.postStartCommand ?? "")) errores.push("devcontainer: postStartCommand no levanta el firewall");
    for (const m of dc.mounts ?? [])
      if (/\.aws|\.ssh|\.env|\.pulumi/.test(String(m))) errores.push(`devcontainer: monta credenciales (${m})`);
    if (!/^USER\s+(?!root)\S+/m.test(leer(".devcontainer/Dockerfile"))) errores.push("devcontainer: el Dockerfile no baja a un usuario sin privilegios");
    if (!/OUTPUT DROP/.test(leer(".devcontainer/init-firewall.sh"))) errores.push("devcontainer: init-firewall.sh sin política DROP");
  }
  return errores;
}

const esMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (esMain) {
  const errores = verificar();
  if (errores.length) {
    console.error(`sandbox-check: ${errores.length} problema(s):`);
    for (const e of errores) console.error(`  - ${e}`);
    process.exit(1);
  }
  console.log("sandbox-check: ok — sandbox de Claude Code aplicado según la política y devcontainer alineado (sin AWS, sin root, sin credenciales).");
}
