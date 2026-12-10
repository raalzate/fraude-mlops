#!/usr/bin/env node
/**
 * Releases de FraudGuard: una versión = un milestone `vX.Y.Z — …` de .github/plan.json, cerrado.
 *
 *   node scripts/release.mjs check                 offline: convención y precondiciones (señal del gate)
 *   node scripts/release.mjs estado                milestones con issues abiertas/cerradas y tags v*
 *   node scripts/release.mjs plan v0.2.0           precondiciones + notas de la release (no escribe)
 *   node scripts/release.mjs plan v0.2.0 --apply   tag anotado + push del tag + GitHub Release +
 *                                                  milestone cerrado (lo confirma el humano)
 *
 * Una release no es «crear un tag»: es la promesa de que esa versión pasó por el ciclo completo.
 * Por eso `plan` exige, y `--apply` no salta, estas precondiciones:
 *   1. la versión es semver y mayor que el último tag v*;
 *   2. existe el milestone `vX.Y.Z — …` y no tiene issues abiertas (el alcance está terminado);
 *   3. se publica desde `main`, con el árbol limpio;
 *   4. el último gate COMPLETO fue verde sobre este mismo HEAD (.git/harness-gate.json): una
 *      release no se hace sobre un commit que nadie verificó.
 * Las notas salen de las issues cerradas del milestone: lo que se entrega es lo que se planeó.
 *
 * `--apply` escribe en GitHub y empuja un tag: `bash.ask` lo frena para que lo confirme el humano.
 * gh necesita credenciales; dentro del sandbox lo corre el humano con `!`.
 */
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = join(dirname(fileURLToPath(import.meta.url)), "..");
const SEMVER = /^v(\d+)\.(\d+)\.(\d+)$/;
const RAMA_RELEASE = "main";

const sh = (cmd, args, opts = {}) =>
  execFileSync(cmd, args, { cwd: RAIZ, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], ...opts }).trim();

export const parse = (v) => {
  const m = SEMVER.exec(v ?? "");
  return m ? m.slice(1).map(Number) : null;
};
export const mayor = (a, b) => {
  const [x, y] = [parse(a), parse(b)];
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] > y[i];
  return false;
};
export const versionDelMilestone = (titulo) => /^(v\d+\.\d+\.\d+)\s+—/.exec(titulo ?? "")?.[1] ?? null;

/**
 * Las precondiciones, puras: reciben los hechos y devuelven la lista de motivos para NO publicar.
 * Así `check` las prueba con cebos sin red ni git.
 */
export function precondiciones({ version, tags, milestone, abiertas, rama, limpio, gate, head }) {
  const no = [];
  if (!parse(version)) no.push(`«${version}» no es semver (vX.Y.Z)`);
  else {
    if (tags.includes(version)) no.push(`el tag ${version} ya existe`);
    const ultimo = tags.filter(parse).sort((a, b) => (mayor(a, b) ? 1 : -1)).at(-1);
    if (ultimo && !mayor(version, ultimo)) no.push(`${version} no es mayor que el último tag (${ultimo})`);
  }
  if (!milestone) no.push(`no hay milestone «${version} — …» en GitHub (declaralo en .github/plan.json)`);
  else if (abiertas > 0) no.push(`el milestone «${milestone}» tiene ${abiertas} issue(s) abierta(s): el alcance no está terminado`);
  if (rama !== RAMA_RELEASE) no.push(`se publica desde ${RAMA_RELEASE}, no desde ${rama}`);
  if (!limpio) no.push("el árbol tiene cambios sin commitear");
  if (!gate) no.push("no hay registro de gate: corré node scripts/gate.mjs");
  else {
    if (gate.modo !== "full") no.push(`el último gate fue «${gate.modo}», no el completo`);
    if (gate.veredicto !== "verde") no.push(`el último gate fue ${gate.veredicto}`);
    if (gate.head !== head) no.push(`el último gate verificó ${gate.head}, no este HEAD (${head})`);
  }
  return no;
}

function plan() {
  return JSON.parse(readFileSync(join(RAIZ, ".github/plan.json"), "utf8"));
}

function check() {
  const errores = [];
  const versiones = plan().milestones.map((m) => versionDelMilestone(m.title)).filter(Boolean);
  if (!versiones.length) errores.push("ningún milestone de .github/plan.json se llama «vX.Y.Z — …»");
  if (new Set(versiones).size !== versiones.length) errores.push("dos milestones con la misma versión");
  // Cebos: cada precondición tiene que morder, y un caso sano tiene que pasar.
  const sano = { version: "v0.2.0", tags: ["v0.1.0"], milestone: "v0.2.0 — x", abiertas: 0, rama: "main",
    limpio: true, gate: { modo: "full", veredicto: "verde", head: "abc" }, head: "abc" };
  if (precondiciones(sano).length) errores.push(`un caso sano no pasa: ${precondiciones(sano).join("; ")}`);
  const cebos = {
    "versión no semver": { version: "0.2" },
    "versión repetida": { tags: ["v0.1.0", "v0.2.0"] },
    "versión menor": { tags: ["v0.3.0"] },
    "sin milestone": { milestone: null },
    "issues abiertas": { abiertas: 2 },
    "otra rama": { rama: "feat/x" },
    "árbol sucio": { limpio: false },
    "sin gate": { gate: null },
    "gate rojo": { gate: { ...sano.gate, veredicto: "rojo" } },
    "gate rápido": { gate: { ...sano.gate, modo: "fast" } },
    "gate de otro commit": { head: "def" },
  };
  for (const [nombre, cambio] of Object.entries(cebos)) {
    if (!precondiciones({ ...sano, ...cambio }).length) errores.push(`la precondición «${nombre}» no muerde`);
  }
  if (errores.length) {
    console.error(`release-check: ${errores.length} problema(s):`);
    for (const e of errores) console.error(`  - ${e}`);
    process.exit(1);
  }
  console.log(`release-check: ok — versiones planeadas ${versiones.join(", ")}; ${Object.keys(cebos).length} precondiciones muerden`);
}

const gh = (args) => JSON.parse(sh("gh", args) || "null");

function milestones(repo) {
  return gh(["api", `repos/${repo}/milestones?state=all&per_page=100`]);
}

function estado() {
  const { repo } = plan();
  const tags = sh("git", ["tag", "-l", "v*"]).split("\n").filter(Boolean);
  console.log(`tags de versión: ${tags.join(", ") || "ninguno"}`);
  console.log(`\nmilestones de ${repo}:`);
  for (const m of milestones(repo)) {
    const v = versionDelMilestone(m.title);
    const marca = m.state === "closed" ? "✓" : m.open_issues ? "…" : "→";
    console.log(`  ${marca} ${m.title}  [${m.closed_issues} cerradas · ${m.open_issues} abiertas]` +
      (v && m.state === "open" && !m.open_issues ? `  ← listo: node scripts/release.mjs plan ${v}` : ""));
  }
  console.log("\nissues abiertas:");
  for (const i of gh(["issue", "list", "--repo", repo, "--state", "open", "--json", "number,title,milestone", "--limit", "50"])) {
    console.log(`  #${i.number} ${i.title}  (${i.milestone?.title ?? "SIN MILESTONE"})`);
  }
}

function planRelease(version, aplicar) {
  const { repo } = plan();
  const ms = milestones(repo).find((m) => versionDelMilestone(m.title) === version);
  const issues = ms ? gh(["issue", "list", "--repo", repo, "--milestone", ms.title, "--state", "all",
    "--json", "number,title,state,labels", "--limit", "200"]) : [];
  const gatePath = join(RAIZ, ".git/harness-gate.json");
  const hechos = {
    version,
    tags: sh("git", ["tag", "-l", "v*"]).split("\n").filter(Boolean),
    milestone: ms?.title ?? null,
    abiertas: issues.filter((i) => i.state === "OPEN").length,
    rama: sh("git", ["rev-parse", "--abbrev-ref", "HEAD"]),
    limpio: sh("git", ["status", "--porcelain"]) === "",
    gate: existsSync(gatePath) ? JSON.parse(readFileSync(gatePath, "utf8")) : null,
    head: sh("git", ["rev-parse", "--short", "HEAD"]),
  };
  const cerradas = issues.filter((i) => i.state === "CLOSED");
  const notas = [`## ${ms?.title ?? version}`, "", "Issues entregadas:", "",
    ...cerradas.map((i) => `- #${i.number} ${i.title}`), "",
    `Verificado: gate completo verde sobre ${hechos.head} (node scripts/gate.mjs).`].join("\n");
  console.log(notas);
  const no = precondiciones(hechos);
  console.log("\nprecondiciones:");
  if (no.length) {
    for (const n of no) console.log(`  ✗ ${n}`);
    console.log("\nNo se publica nada.");
    process.exit(1);
  }
  console.log("  ✓ todas");
  if (!aplicar) {
    console.log(`\nDry-run. Para publicar: node scripts/release.mjs plan ${version} --apply (lo confirma el humano)`);
    return;
  }
  const archivo = join(mkdtempSync(join(tmpdir(), "release-")), "notas.md");
  writeFileSync(archivo, notas);
  sh("git", ["tag", "-a", version, "-m", `${ms.title}\n\n${notas}`]);
  sh("git", ["push", "origin", version], { stdio: "inherit" });
  sh("gh", ["release", "create", version, "--repo", repo, "--verify-tag", "--title", ms.title, "--notes-file", archivo]);
  sh("gh", ["api", "-X", "PATCH", `repos/${repo}/milestones/${ms.number}`, "-f", "state=closed"]);
  console.log(`\npublicada ${version}: tag, GitHub Release y milestone cerrado.`);
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const [cmd, version, ...resto] = process.argv.slice(2);
  try {
    if (cmd === "check") check();
    else if (cmd === "estado") estado();
    else if (cmd === "plan" && version) planRelease(version, resto.includes("--apply"));
    else {
      console.error("uso: node scripts/release.mjs check | estado | plan vX.Y.Z [--apply]");
      process.exit(2);
    }
  } catch (err) {
    console.error(`✗ ${String(err.stderr || err.message).trim().split("\n").slice(-2).join(" ")}`);
    process.exit(1);
  }
}
