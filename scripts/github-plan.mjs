#!/usr/bin/env node
/**
 * El plan de trabajo en GitHub, como código: `.github/plan.json` declara labels,
 * milestones e issues semilla; este script lo valida, lo compara y lo aplica.
 *
 *   node scripts/github-plan.mjs check          # SIN red — señal del gate
 *   node scripts/github-plan.mjs plan           # lee GitHub y muestra qué cambiaría (no escribe)
 *   node scripts/github-plan.mjs apply          # crea lo que falta (idempotente: por título)
 *
 * Por qué existe: con milestones e issues creados a mano, el tablero dice lo que
 * alguien recordó cargar. Declarado y verificado, el plan es revisable en un PR y
 * cualquier clon puede reconstruirlo. La política que hace cumplir `check` es la
 * misma que `sdd-github.mjs` exige al crear una feature: **ninguna issue sin
 * milestone**, y ningún label que el plan no declare (tampoco en las plantillas).
 */
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const RAIZ = path.resolve(fileURLToPath(new URL("..", import.meta.url)));
const PLAN = path.join(RAIZ, ".github", "plan.json");
const PLANTILLAS = path.join(RAIZ, ".github", "ISSUE_TEMPLATE");

const leerPlan = () => JSON.parse(fs.readFileSync(PLAN, "utf8"));

// ── check: validación offline ────────────────────────────────────────────────

/** Labels que una plantilla de issue pone por defecto (`labels: [a, b]` o lista YAML). */
function labelsDePlantilla(texto) {
  const enLinea = texto.match(/^labels:\s*\[(.*)\]\s*$/m);
  if (enLinea) {
    return enLinea[1].split(",").map((l) => l.trim().replace(/^["']|["']$/g, "")).filter(Boolean);
  }
  const bloque = texto.match(/^labels:\s*\n((?:\s+-\s+.+\n?)+)/m);
  if (!bloque) return [];
  return bloque[1].split("\n").map((l) => l.replace(/^\s+-\s+/, "").trim().replace(/^["']|["']$/g, "")).filter(Boolean);
}

export function validar(plan, plantillas = {}) {
  const errores = [];
  const labels = new Set();
  for (const l of plan.labels ?? []) {
    if (!l.name) errores.push("label sin `name`");
    else if (labels.has(l.name)) errores.push(`label duplicado: ${l.name}`);
    labels.add(l.name);
    if (!/^[0-9A-Fa-f]{6}$/.test(l.color ?? "")) errores.push(`label ${l.name}: \`color\` tiene que ser hex de 6 (sin #)`);
    if (!l.description) errores.push(`label ${l.name}: sin descripción — un label que no dice para qué es no se usa`);
  }

  const milestones = new Map();
  for (const m of plan.milestones ?? []) {
    if (!m.title) errores.push("milestone sin `title`");
    else if (milestones.has(m.title)) errores.push(`milestone duplicado: ${m.title}`);
    milestones.set(m.title, m);
    if (!m.description) errores.push(`milestone «${m.title}»: sin descripción (qué entra y qué no)`);
    if (!["open", "closed"].includes(m.state ?? "open")) errores.push(`milestone «${m.title}»: state open|closed`);
  }

  const titulos = new Set();
  for (const i of plan.issues ?? []) {
    const id = `issue «${i.title}»`;
    if (titulos.has(i.title)) errores.push(`${id}: título duplicado (el título es la clave de idempotencia)`);
    titulos.add(i.title);
    if (!i.milestone) errores.push(`${id}: sin milestone — política del plan, ninguna issue nace fuera de un milestone`);
    else if (!milestones.has(i.milestone)) errores.push(`${id}: milestone «${i.milestone}» no está declarado`);
    else if (milestones.get(i.milestone).state === "closed" && i.state !== "closed")
      errores.push(`${id}: abierta dentro de un milestone cerrado`);
    for (const l of i.labels ?? []) if (!labels.has(l)) errores.push(`${id}: label «${l}» no está declarado`);
    if (!/^## Criterios de aceptación\s*\n(?:.*\n)*?\s*- \[[ xX]\] /m.test(i.body ?? ""))
      errores.push(`${id}: sin «## Criterios de aceptación» con al menos un \`- [ ]\` (de ahí lee task.mjs la evidencia)`);
  }

  for (const [archivo, texto] of Object.entries(plantillas)) {
    for (const l of labelsDePlantilla(texto))
      if (!labels.has(l)) errores.push(`plantilla ${archivo}: label «${l}» no está en el plan (GitHub lo descarta en silencio)`);
  }
  return errores;
}

function leerPlantillas() {
  if (!fs.existsSync(PLANTILLAS)) return {};
  return Object.fromEntries(
    fs
      .readdirSync(PLANTILLAS)
      .filter((f) => /\.ya?ml$/.test(f) && f !== "config.yml")
      .map((f) => [f, fs.readFileSync(path.join(PLANTILLAS, f), "utf8")]),
  );
}

// ── plan / apply: contra GitHub ──────────────────────────────────────────────

const gh = (args) => execFileSync("gh", args, { cwd: RAIZ, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim();
const ghJson = (args) => JSON.parse(gh(args) || "[]");

function estadoRemoto(repo) {
  return {
    labels: new Set(ghJson(["label", "list", "--repo", repo, "--limit", "300", "--json", "name"]).map((l) => l.name)),
    milestones: new Map(
      ghJson(["api", `repos/${repo}/milestones?state=all&per_page=100`]).map((m) => [m.title, m]),
    ),
    issues: new Set(
      ghJson(["issue", "list", "--repo", repo, "--state", "all", "--limit", "500", "--json", "title"]).map((i) => i.title),
    ),
  };
}

function diferencia(plan, remoto) {
  const cambios = [];
  for (const l of plan.labels) if (!remoto.labels.has(l.name)) cambios.push({ tipo: "label", l });
  for (const m of plan.milestones) {
    const r = remoto.milestones.get(m.title);
    if (!r) cambios.push({ tipo: "milestone", m });
    else if ((m.state ?? "open") !== r.state) cambios.push({ tipo: "milestone-estado", m, numero: r.number });
  }
  for (const i of plan.issues) if (!remoto.issues.has(i.title)) cambios.push({ tipo: "issue", i });
  return cambios;
}

const describir = (c) =>
  ({
    label: () => `+ label      ${c.l.name}`,
    milestone: () => `+ milestone  ${c.m.title} [${c.m.state ?? "open"}]`,
    "milestone-estado": () => `~ milestone  ${c.m.title} → ${c.m.state}`,
    issue: () => `+ issue      ${c.i.title}  (${c.i.milestone})`,
  })[c.tipo]();

function aplicar(plan, cambios) {
  const repo = plan.repo;
  // Orden: labels y milestones antes que las issues que los usan.
  for (const c of cambios.filter((x) => x.tipo === "label"))
    gh(["label", "create", c.l.name, "--repo", repo, "--color", c.l.color, "--description", c.l.description, "--force"]);
  for (const c of cambios.filter((x) => x.tipo === "milestone"))
    gh(["api", "-X", "POST", `repos/${repo}/milestones`, "-f", `title=${c.m.title}`, "-f", `description=${c.m.description}`]);
  for (const c of cambios.filter((x) => x.tipo === "issue")) {
    const url = gh([
      "issue", "create", "--repo", repo, "--title", c.i.title, "--body", c.i.body,
      "--milestone", c.i.milestone, ...(c.i.labels?.length ? ["--label", c.i.labels.join(",")] : []),
    ]);
    if (c.i.state === "closed") gh(["issue", "close", url.split("/").pop(), "--repo", repo, "--reason", "completed"]);
    console.log(`  ${url}`);
  }
  // Los milestones se cierran al final: GitHub no deja crear issues en uno cerrado.
  const remotos = new Map(ghJson(["api", `repos/${repo}/milestones?state=all&per_page=100`]).map((m) => [m.title, m]));
  for (const m of plan.milestones) {
    const r = remotos.get(m.title);
    if (r && r.state !== (m.state ?? "open"))
      gh(["api", "-X", "PATCH", `repos/${repo}/milestones/${r.number}`, "-f", `state=${m.state ?? "open"}`]);
  }
}

// ── Ejecución ────────────────────────────────────────────────────────────────

const esMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (esMain) {
  const sub = process.argv[2] ?? "check";
  const plan = leerPlan();
  const errores = validar(plan, leerPlantillas());
  if (errores.length) {
    console.error(`github-plan: ${errores.length} problema(s) en .github/plan.json o sus plantillas:`);
    for (const e of errores) console.error(`  - ${e}`);
    process.exit(1);
  }
  if (sub === "check") {
    console.log(
      `github-plan: ok — ${plan.labels.length} labels, ${plan.milestones.length} milestones, ${plan.issues.length} issues; todas con milestone y criterios.`,
    );
    process.exit(0);
  }
  if (sub !== "plan" && sub !== "apply") {
    console.error("Subcomandos: check · plan · apply");
    process.exit(2);
  }
  const cambios = diferencia(plan, estadoRemoto(plan.repo));
  if (!cambios.length) {
    console.log(`github-plan: ${plan.repo} ya coincide con el plan.`);
    process.exit(0);
  }
  console.log(`${sub === "plan" ? "PLAN (no escribe)" : "APLICANDO"} — ${plan.repo}:`);
  for (const c of cambios) console.log(`  ${describir(c)}`);
  if (sub === "apply") aplicar(plan, cambios);
  else console.log("Para aplicarlo: node scripts/github-plan.mjs apply");
}
