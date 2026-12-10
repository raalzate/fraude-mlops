#!/usr/bin/env node
/**
 * La wiki de GitHub, con fuente versionada en `wiki/` y verificada por el gate.
 *
 *   node scripts/wiki-sync.mjs check              # SIN red — señal del gate
 *   node scripts/wiki-sync.mjs publish            # dry-run: qué páginas cambiarían en <repo>.wiki.git
 *   node scripts/wiki-sync.mjs publish --apply    # clona la wiki, copia wiki/ y empuja
 *
 * Por qué existe: la wiki de GitHub es OTRO repo (`<repo>.wiki.git`) que se edita desde la web,
 * sin revisión y sin gate. Ahí los enlaces se rompen y las rutas al código quedan apuntando a
 * archivos que ya no existen, y nadie se entera. Con la fuente en `wiki/`, la wiki viaja en el
 * mismo PR que el cambio que la vuelve falsa, y `check` falla si:
 *   - un `[[Enlace]]` no tiene página (`Enlace con espacios` → `Enlace-con-espacios.md`);
 *   - una página no está en `_Sidebar.md` (página huérfana: nadie la encuentra);
 *   - una ruta del repo citada entre backticks (`proyect/…`, `scripts/…`, `docs/…`) no existe.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const RAIZ = path.resolve(fileURLToPath(new URL("..", import.meta.url)));
const WIKI = path.join(RAIZ, "wiki");
const REPO = JSON.parse(fs.readFileSync(path.join(RAIZ, ".github", "plan.json"), "utf8")).repo;

// Raíces del repo que, citadas en la wiki, tienen que existir. Las rutas relativas a la raíz.
const RAICES = ["proyect/", "infra/", "scripts/", "docs/", "wiki/", ".github/", ".claude/", ".githooks/", ".devcontainer/"];
const ARCHIVOS_RAIZ = ["CLAUDE.md", "CONSTITUTION.md", "STATUS.md"];

const nfc = (s) => s.normalize("NFC");
const archivoDePagina = (titulo) => `${nfc(titulo).trim().replace(/\s+/g, "-")}.md`;

export function paginas(dir = WIKI) {
  return fs.readdirSync(dir).filter((f) => f.endsWith(".md")).map(nfc);
}

export function verificar(dir = WIKI, raiz = RAIZ) {
  const errores = [];
  const todas = new Set(paginas(dir));
  const contenido = Object.fromEntries([...todas].map((p) => [p, nfc(fs.readFileSync(path.join(dir, p), "utf8"))]));

  for (const [pagina, texto] of Object.entries(contenido)) {
    // Los bloques de código son ejemplos: no se leen como enlaces ni como rutas.
    const prosa = texto.replace(/```[\s\S]*?```/g, "");
    for (const m of prosa.matchAll(/\[\[([^\]|]+)(?:\|[^\]]+)?\]\]/g)) {
      const destino = archivoDePagina(m[1]);
      if (!todas.has(destino)) errores.push(`${pagina}: [[${m[1]}]] no tiene página (${destino})`);
    }
    for (const m of prosa.matchAll(/`([^`\n]+)`/g)) {
      for (const palabra of m[1].split(/\s+/)) {
        const ruta = palabra.replace(/[),.;:]+$/, "");
        const esRuta = RAICES.some((r) => ruta.startsWith(r)) || ARCHIVOS_RAIZ.includes(ruta);
        if (!esRuta || /[<>*{}]/.test(ruta)) continue;
        if (!fs.existsSync(path.join(raiz, ruta))) errores.push(`${pagina}: cita \`${ruta}\`, que no existe en el repo`);
      }
    }
  }

  const sidebar = contenido["_Sidebar.md"];
  if (!sidebar) errores.push("falta _Sidebar.md: sin índice, las páginas no se encuentran");
  else {
    const enSidebar = new Set([...sidebar.matchAll(/\[\[([^\]|]+)/g)].map((m) => archivoDePagina(m[1])));
    for (const p of todas) {
      if (p.startsWith("_")) continue;
      if (!enSidebar.has(p)) errores.push(`${p}: no está en _Sidebar.md (página huérfana)`);
    }
  }
  if (!todas.has("Home.md")) errores.push("falta Home.md: es la portada de la wiki");
  return errores;
}

function publicar(apply) {
  const url = `https://github.com/${REPO}.wiki.git`;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "wiki-"));
  try {
    execFileSync("git", ["clone", "-q", "--depth", "1", url, tmp], { stdio: ["ignore", "pipe", "pipe"] });
  } catch {
    console.error(
      [
        `No se pudo clonar ${url}.`,
        "GitHub crea el repo de la wiki recién con la PRIMERA página: entrá a",
        `https://github.com/${REPO}/wiki, creá «Home» con cualquier texto y volvé a correr esto.`,
      ].join("\n"),
    );
    process.exit(1);
  }
  const remotas = new Set(fs.readdirSync(tmp).filter((f) => f.endsWith(".md")).map(nfc));
  const cambios = [];
  for (const p of paginas()) {
    const nuevo = fs.readFileSync(path.join(WIKI, p), "utf8");
    const destino = path.join(tmp, p);
    const viejo = fs.existsSync(destino) ? fs.readFileSync(destino, "utf8") : null;
    if (viejo !== nuevo) cambios.push(`${viejo === null ? "+" : "~"} ${p}`);
    if (apply) fs.writeFileSync(destino, nuevo);
    remotas.delete(p);
  }
  // Páginas que existen sólo en la web: se avisan, no se borran (pueden ser de otra persona).
  for (const p of remotas) cambios.push(`? ${p} (sólo en la web: no se toca)`);

  if (!cambios.length) {
    console.log("wiki-sync: la wiki publicada ya coincide con wiki/.");
    return;
  }
  console.log(`${apply ? "PUBLICANDO" : "DRY-RUN (no escribe)"} — ${url}`);
  for (const c of cambios) console.log(`  ${c}`);
  if (!apply) {
    console.log("Para publicar: node scripts/wiki-sync.mjs publish --apply");
    return;
  }
  const sha = execFileSync("git", ["rev-parse", "--short", "HEAD"], { cwd: RAIZ, encoding: "utf8" }).trim();
  const git = (args) => execFileSync("git", args, { cwd: tmp, stdio: "inherit" });
  git(["add", "--all"]);
  git(["commit", "-q", "-m", `docs(wiki): sincroniza con wiki/ de ${sha}`]);
  git(["push", "-q", "origin", "HEAD"]);
  console.log(`wiki-sync: publicada desde ${sha}.`);
}

const esMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (esMain) {
  const [sub = "check", ...flags] = process.argv.slice(2);
  const errores = verificar();
  if (errores.length) {
    console.error(`wiki-sync: ${errores.length} problema(s) en wiki/:`);
    for (const e of errores) console.error(`  - ${e}`);
    process.exit(1);
  }
  if (sub === "check") {
    console.log(`wiki-sync: ok — ${paginas().length} páginas, enlaces y rutas al repo resuelven, ninguna huérfana.`);
  } else if (sub === "publish") {
    publicar(flags.includes("--apply"));
  } else {
    console.error("Subcomandos: check · publish [--apply]");
    process.exit(2);
  }
}
