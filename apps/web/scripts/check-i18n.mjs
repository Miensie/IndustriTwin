// Vérifie le catalogue anglais : chaque texte passé à t(), msg(), tr() ou translate() a sa
// traduction dans src/lib/i18n/en.ts, et aucune traduction n'est orpheline.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("../src/", import.meta.url).pathname;
const files = [];
(function walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) walk(p);
    else if (/\.(tsx?|json)$/.test(name) && !p.endsWith("i18n/en.ts")) files.push(p);
  }
})(root);

const used = new Set();
const call = /\b(?:t|msg|tr)\(\s*("(?:[^"\\]|\\.)*")|translate\([^,]+,\s*("(?:[^"\\]|\\.)*")/g;
for (const f of files) {
  const text = readFileSync(f, "utf-8");
  if (f.endsWith("spec-templates.json")) {
    for (const t of JSON.parse(text)) used.add(t.title).add(t.description);
    continue;
  }
  for (const m of text.matchAll(call)) used.add(JSON.parse(m[1] ?? m[2]));
}

const source = readFileSync(join(root, "lib/i18n/en.ts"), "utf-8");
const keys = new Set([...source.matchAll(/^\s+("(?:[^"\\]|\\.)*"):/gm)].map((m) => JSON.parse(m[1])));
const missing = [...used].filter((k) => !keys.has(k)).sort();
const orphans = [...keys].filter((k) => !used.has(k)).sort();
for (const k of missing) console.error(`Traduction anglaise manquante : ${JSON.stringify(k)}`);
for (const k of orphans) console.error(`Traduction orpheline (plus utilisée) : ${JSON.stringify(k)}`);
if (missing.length || orphans.length) process.exit(1);
console.log(`i18n : ${keys.size} textes traduits, catalogue complet.`);
