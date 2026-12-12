#!/usr/bin/env node
/**
 * Escáner de secretos, offline: ningún archivo versionado lleva una credencial.
 *
 *   node scripts/secretos.mjs          revisa los archivos que git versiona (y los nuevos sin ignorar)
 *
 * Por qué acá y no sólo en GitHub: el push protection de GitHub mira DESPUÉS del commit; un secreto
 * que llegó a la historia ya hay que rotarlo. Esta señal corre en el gate y en el pre-commit.
 * Por qué patrones concretos y no entropía: una regla que muerde de más se apaga (ley 4); estos
 * prefijos (AKIA, ghp_, xoxb-, BEGIN PRIVATE KEY…) no tienen falsos positivos razonables.
 *
 * Un falso positivo legítimo (un ejemplo en la documentación) se marca en la MISMA línea con
 * `secretos:ignorar` — visible en el diff, revisable en el PR.
 */
import { execFileSync } from "node:child_process";
import { readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const RAIZ = join(dirname(fileURLToPath(import.meta.url)), "..");

export const PATRONES = [
  ["clave de acceso AWS", /\b(AKIA|ASIA)[0-9A-Z]{16}\b/],
  ["secreto AWS", /aws_secret_access_key\s*[=:]\s*['"]?[A-Za-z0-9/+=]{40}/i],
  ["token de GitHub", /\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{60,}/],
  ["token de Slack", /\bxox[baprs]-[A-Za-z0-9-]{10,}/],
  ["clave privada", /-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY( BLOCK)?-----/],
  ["clave de API de Anthropic/OpenAI", /\bsk-(ant-)?[A-Za-z0-9_-]{32,}/],
  ["contraseña en texto plano", /\b(password|passwd|contraseña|secret)\s*[=:]\s*['"][^'"\s]{8,}['"]/i],
];
const IGNORAR = "secretos:ignorar";
const BINARIO = /\.(joblib|pkl|png|jpe?g|gif|pdf|pptx|zip|gz|parquet|ico|woff2?)$/i;

/** Hallazgos en un texto: [{linea, tipo}]. Pura, para probarla con cebos. */
export function buscar(texto) {
  const out = [];
  texto.split("\n").forEach((l, i) => {
    if (l.includes(IGNORAR)) return;
    for (const [tipo, re] of PATRONES) if (re.test(l)) out.push({ linea: i + 1, tipo });
  });
  return out;
}

function archivos() {
  const out = execFileSync("git", ["ls-files", "-co", "--exclude-standard"], { cwd: RAIZ, encoding: "utf8" });
  return out.split("\n").filter((f) => f && !BINARIO.test(f));
}

function autoprueba() {
  // Cebos armados en tiempo de ejecución: este archivo no lleva un secreto literal.
  const cebos = [
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "gh" + "p_" + "a".repeat(36),
    "-----BEGIN " + "PRIVATE KEY-----",
    'password = "' + "s3cr3t0-largo" + '"',
  ];
  const sanos = ["Key=Project,Values=FraudGuard", "password = os.environ['DB_PASSWORD']"];
  const fallas = [];
  for (const c of cebos) if (!buscar(c).length) fallas.push(`no detecta: ${c.slice(0, 12)}…`);
  for (const s of sanos) if (buscar(s).length) fallas.push(`falso positivo: ${s}`);
  return fallas;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const fallas = autoprueba();
  if (fallas.length) {
    console.error(`secretos: el escáner no muerde bien:\n  - ${fallas.join("\n  - ")}`);
    process.exit(1);
  }
  const hallazgos = [];
  let n = 0;
  for (const f of archivos()) {
    let st;
    try { st = statSync(join(RAIZ, f)); } catch { continue; }
    if (!st.isFile() || st.size > 2_000_000) continue;
    n++;
    for (const h of buscar(readFileSync(join(RAIZ, f), "utf8"))) hallazgos.push(`${f}:${h.linea}  ${h.tipo}`);
  }
  if (hallazgos.length) {
    console.error(`secretos: ${hallazgos.length} posible(s) secreto(s) — rotalo y sacalo de la historia:`);
    for (const h of hallazgos) console.error(`  ${h}`);
    console.error(`(un ejemplo legítimo se marca en la misma línea con «${IGNORAR}»)`);
    process.exit(1);
  }
  console.log(`secretos: ok — ${n} archivos sin credenciales (${PATRONES.length} patrones, autoprueba verde)`);
}
