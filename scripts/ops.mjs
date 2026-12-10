#!/usr/bin/env node
/**
 * Operación de FraudGuard en AWS — el ÚNICO camino del arnés para mirar la nube, y sólo mirar.
 *
 *   node scripts/ops.mjs check               offline: config y guardas (señal del gate)
 *   node scripts/ops.mjs infra               recursos con el tag del proyecto, por servicio
 *   node scripts/ops.mjs salud               servicio ECS (deseadas/corriendo) y targets del ALB
 *   node scripts/ops.mjs logs [--desde 30m] [--filtro TEXTO]
 *   node scripts/ops.mjs costos              FinOps: gasto del mes por servicio y pronóstico
 *
 * Tres guardas, por código y no por buena voluntad (todas probadas por `check`):
 *  1. SÓLO LECTURA: toda llamada pasa por `aws()`, que rechaza una operación que no empiece por
 *     describe/list/get/tail/filter/lookup. Cambiar la nube es de `infra/deploy.sh`, y lo
 *     confirma el humano.
 *  2. ALCANCE: antes de leer nada verifica que la identidad sea de la cuenta declarada en
 *     `ops.account`; otra cuenta (otro perfil, otro cliente) no se toca. La región es la de
 *     `ops.region`.
 *  3. EL PROYECTO, NO LA CUENTA: el inventario filtra por el tag `ops.tag` (Project=FraudGuard):
 *     lo de otros proyectos de la misma cuenta no aparece ni se opera.
 *
 * Las credenciales: el sandbox no deja leer ~/.aws. Lo corre el humano con `!`, o el agente si
 * el humano declara este script en `sandbox.excludedCommands` (ver wiki/Operación-en-AWS.md).
 * Configuración: bloque `ops` de .claude/harness.config.json.
 */
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = join(dirname(fileURLToPath(import.meta.url)), "..");
const LECTURA = /^(describe|list|get|tail|filter|lookup)(-|$)/;

export function cargarOps(raiz = RAIZ) {
  const cfg = JSON.parse(readFileSync(join(raiz, ".claude/harness.config.json"), "utf8"));
  return cfg.ops;
}

/** Errores de configuración: vacío = bien. */
export function revisarOps(ops) {
  const e = [];
  if (!ops) return ["falta el bloque `ops` en .claude/harness.config.json"];
  if (!/^\d{12}$/.test(String(ops.account ?? ""))) e.push("ops.account: 12 dígitos (la cuenta del proyecto)");
  if (!/^[a-z]{2}-[a-z]+-\d$/.test(ops.region ?? "")) e.push("ops.region: una región de AWS (us-east-2)");
  if (!ops.tag?.key || !ops.tag?.value) e.push("ops.tag: {key, value} con el que se etiqueta todo recurso del proyecto");
  if (!ops.logGroup?.startsWith("/")) e.push("ops.logGroup: el log group de la API (/ecs/...)");
  if (!ops.cluster || !ops.service) e.push("ops.cluster y ops.service: el servicio ECS de la API");
  return e;
}

/** Guarda 1: sólo operaciones de lectura. Devuelve el motivo del rechazo, o null. */
export function rechazo(servicio, operacion) {
  if (!LECTURA.test(operacion)) {
    return `ops.mjs sólo lee: \`aws ${servicio} ${operacion}\` cambiaría la nube. ` +
      "Los cambios van por infra/deploy.sh y los confirma el humano.";
  }
  return null;
}

/** Guarda 2: la identidad tiene que ser de la cuenta declarada. */
export function fueraDeAlcance(identidad, ops) {
  return identidad?.Account === String(ops.account) ? null
    : `la identidad es de la cuenta ${identidad?.Account ?? "?"}, fuera del alcance del proyecto ` +
      `(ops.account = ${ops.account}). ¿Otro AWS_PROFILE?`;
}

function aws(ops, servicio, operacion, args = [], { region = ops.region, json = true } = {}) {
  const motivo = rechazo(servicio, operacion);
  if (motivo) throw new Error(motivo);
  const perfil = process.env.AWS_PROFILE || ops.profile;
  const argv = [servicio, operacion, ...args, "--region", region,
    ...(perfil ? ["--profile", perfil] : []), ...(json ? ["--output", "json"] : [])];
  const out = execFileSync("aws", argv, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
  return json ? JSON.parse(out || "{}") : out;
}

function verificarAlcance(ops) {
  const id = aws(ops, "sts", "get-caller-identity");
  const motivo = fueraDeAlcance(id, ops);
  if (motivo) { console.error(`✗ ${motivo}`); process.exit(4); }
  console.log(`cuenta ${id.Account} · región ${ops.region} · ${id.Arn.split("/").slice(0, 2).join("/")}`);
}

function infra(ops) {
  const r = aws(ops, "resourcegroupstaggingapi", "get-resources",
    ["--tag-filters", `Key=${ops.tag.key},Values=${ops.tag.value}`]);
  const porServicio = {};
  for (const { ResourceARN } of r.ResourceTagMappingList ?? []) {
    const [, , servicio, , , ...resto] = ResourceARN.split(":");
    (porServicio[servicio] ??= []).push(resto.join(":"));
  }
  const total = Object.values(porServicio).reduce((n, l) => n + l.length, 0);
  console.log(`\n${total} recurso(s) con ${ops.tag.key}=${ops.tag.value}:`);
  for (const [s, l] of Object.entries(porServicio).sort()) {
    console.log(`  ${s} (${l.length})`);
    for (const x of l.sort()) console.log(`    ${x}`);
  }
  if (!total) console.log("  ninguno: el stack no está desplegado (o los recursos no llevan el tag)");
}

function salud(ops) {
  const s = aws(ops, "ecs", "describe-services", ["--cluster", ops.cluster, "--services", ops.service]);
  const svc = s.services?.[0];
  if (!svc || svc.status === "INACTIVE") { console.log("\nservicio ECS: no existe (stack sin desplegar)"); return; }
  console.log(`\nservicio ${svc.serviceName}: ${svc.runningCount}/${svc.desiredCount} tareas corriendo` +
    ` · ${svc.deployments.length} despliegue(s) · ${svc.deployments[0]?.rolloutState ?? "?"}`);
  for (const ev of svc.events.slice(0, 3)) console.log(`  ${ev.createdAt}  ${ev.message}`);
  for (const lb of svc.loadBalancers ?? []) {
    const th = aws(ops, "elbv2", "describe-target-health", ["--target-group-arn", lb.targetGroupArn]);
    const estados = th.TargetHealthDescriptions.map((t) => t.TargetHealth.State);
    console.log(`targets del ALB: ${estados.join(", ") || "ninguno"}`);
  }
}

function logs(ops, argv) {
  const desde = valor(argv, "--desde") ?? "30m";
  const filtro = valor(argv, "--filtro");
  const out = aws(ops, "logs", "tail", [ops.logGroup, "--since", desde,
    ...(filtro ? ["--filter-pattern", filtro] : []), "--format", "short"], { json: false });
  console.log(out.trim() || `(sin eventos en ${desde})`);
}

function costos(ops) {
  // Cost Explorer es global (endpoint en us-east-1). Requiere el tag activado como «cost
  // allocation tag» en Billing; sin eso el filtro por tag da 0 y se muestra la cuenta entera.
  const hoy = new Date();
  const ini = new Date(Date.UTC(hoy.getUTCFullYear(), hoy.getUTCMonth(), 1));
  const fin = new Date(Date.UTC(hoy.getUTCFullYear(), hoy.getUTCMonth() + 1, 1));
  const d = (x) => x.toISOString().slice(0, 10);
  const filtro = JSON.stringify({ Tags: { Key: ops.tag.key, Values: [ops.tag.value] } });
  const periodoHoy = `Start=${d(ini)},End=${d(new Date(hoy.getTime() + 864e5))}`;
  const r = aws(ops, "ce", "get-cost-and-usage", ["--time-period", periodoHoy, "--granularity", "MONTHLY",
    "--metrics", "UnblendedCost", "--filter", filtro, "--group-by", "Type=DIMENSION,Key=SERVICE"],
  { region: "us-east-1" });
  const grupos = r.ResultsByTime?.[0]?.Groups ?? [];
  let total = 0;
  console.log(`\ngasto de ${d(ini).slice(0, 7)} con ${ops.tag.key}=${ops.tag.value}:`);
  for (const g of grupos.sort((a, b) => b.Metrics.UnblendedCost.Amount - a.Metrics.UnblendedCost.Amount)) {
    const v = Number(g.Metrics.UnblendedCost.Amount);
    total += v;
    if (v >= 0.01) console.log(`  US$ ${v.toFixed(2).padStart(8)}  ${g.Keys[0]}`);
  }
  console.log(`  US$ ${total.toFixed(2).padStart(8)}  TOTAL`);
  try {
    const p = aws(ops, "ce", "get-cost-forecast", ["--time-period", `Start=${d(new Date(hoy.getTime() + 864e5))},End=${d(fin)}`,
      "--metric", "UNBLENDED_COST", "--granularity", "MONTHLY", "--filter", filtro], { region: "us-east-1" });
    console.log(`  pronóstico al cierre del mes: US$ ${(total + Number(p.Total.Amount)).toFixed(2)}`);
  } catch { console.log("  pronóstico: sin datos suficientes todavía"); }
  if (ops.monthlyBudgetUsd) console.log(`  presupuesto declarado: US$ ${ops.monthlyBudgetUsd}/mes (aws.budgets en infra/)`);
}

const valor = (argv, k) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : undefined; };

function check(ops) {
  const errores = revisarOps(ops);
  // Las guardas tienen que morder: cebos que deben rechazarse y lecturas que deben pasar.
  for (const [s, o] of [["ecs", "update-service"], ["s3", "rm"], ["ec2", "terminate-instances"],
    ["cloudformation", "delete-stack"], ["iam", "create-access-key"]]) {
    if (!rechazo(s, o)) errores.push(`la guarda de sólo lectura deja pasar \`aws ${s} ${o}\``);
  }
  for (const [s, o] of [["ecs", "describe-services"], ["logs", "tail"], ["ce", "get-cost-and-usage"]]) {
    if (rechazo(s, o)) errores.push(`la guarda de sólo lectura rechaza una lectura: \`aws ${s} ${o}\``);
  }
  if (ops && !fueraDeAlcance({ Account: "000000000000" }, ops)) errores.push("la guarda de alcance acepta otra cuenta");
  if (ops && fueraDeAlcance({ Account: String(ops.account) }, ops)) errores.push("la guarda de alcance rechaza la cuenta del proyecto");
  if (errores.length) {
    console.error(`ops-check: ${errores.length} problema(s):`);
    for (const e of errores) console.error(`  - ${e}`);
    process.exit(1);
  }
  console.log(`ops-check: ok — sólo lectura, cuenta ${ops.account}, región ${ops.region}, tag ${ops.tag.key}=${ops.tag.value}`);
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const [cmd = "infra", ...argv] = process.argv.slice(2);
  const ops = cargarOps();
  const acciones = { infra, salud, logs: (o) => logs(o, argv), costos };
  if (cmd === "check") check(ops);
  else if (acciones[cmd]) {
    const e = revisarOps(ops);
    if (e.length) { console.error(e.join("\n")); process.exit(1); }
    try {
      verificarAlcance(ops);
      acciones[cmd](ops);
    } catch (err) {
      console.error(`✗ ${String(err.stderr || err.message).trim().split("\n").slice(-2).join(" ")}`);
      process.exit(1);
    }
  } else {
    console.error("uso: node scripts/ops.mjs check|infra|salud|logs [--desde 30m] [--filtro X]|costos");
    process.exit(2);
  }
}
