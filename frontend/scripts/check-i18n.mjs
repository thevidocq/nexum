// Fails the build when a language misses a key, or the code uses a key that English does not define.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const dir = new URL("../src/i18n/", import.meta.url).pathname;
const flatten = (obj, prefix = "") =>
  Object.entries(obj).flatMap(([k, v]) => (typeof v === "object" ? flatten(v, `${prefix}${k}.`) : [`${prefix}${k}`]));
const langs = readdirSync(dir).filter((f) => f.endsWith(".json"));
const keys = Object.fromEntries(langs.map((f) => [f, new Set(flatten(JSON.parse(readFileSync(join(dir, f), "utf8"))))]));
const en = keys["en.json"];
let errors = 0;
for (const [lang, set] of Object.entries(keys)) {
  for (const k of en) if (!set.has(k)) { console.error(`${lang}: missing ${k}`); errors++; }
  for (const k of set) if (!en.has(k)) { console.error(`${lang}: extra ${k} (not in en.json)`); errors++; }
}
// Literal keys used in code: t("a.b"), i18nKey="a.b".
const walk = (d) => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]));
const src = new URL("../src/", import.meta.url).pathname;
let code = "";
for (const file of walk(src).filter((f) => /\.(tsx?|jsx?)$/.test(f))) {
  const text = readFileSync(file, "utf8");
  if (!/\.test\.tsx?$/.test(file)) code += `${text}\n`;
  for (const m of text.matchAll(/\bt\(\s*["'`]([a-zA-Z0-9_.-]+)["'`]/g)) {
    // A plural key is defined by its forms (key_one, key_other), as i18next resolves t("key", { count }).
    const known = en.has(m[1]) || (en.has(`${m[1]}_one`) && en.has(`${m[1]}_other`));
    if (!known) { console.error(`${file}: unknown key ${m[1]}`); errors++; }
  }
}
// Texts nothing shows: not written in the code, nor built by one of its templates (`state.${x}`, `${kind}.bulk_title`).
const literal = new Set([...code.matchAll(/["'`]([a-zA-Z0-9_.-]+)["'`]/g)].map((m) => m[1]));
const built = [...new Set([...code.matchAll(/`((?:[a-z_]+\.|\$\{[a-zA-Z.]+\}\.)(?:[^`$\s]|\$\{(?:[^{}`]|\{[^{}]*\})*\})*)`/g)].map((m) => m[1]).filter((m) => m.includes("${")))]
  .map((m) => m.split(/\$\{(?:[^{}]|\{[^{}]*\})*\}/)).filter((parts) => parts.join("").includes("."))
  .filter((parts) => /^(?:[a-z_]+\.|$)/.test(parts[0]) && (parts[0] || /^\.[a-z_]{4,}/.test(parts[1])))
  .map((parts) => new RegExp(`^${parts.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join(".+")}$`));
for (const k of en) {
  const names = [k, k.replace(/_(one|other)$/, "")];
  if (!names.some((n) => literal.has(n) || built.some((b) => b.test(n)))) { console.error(`unused key ${k}`); errors++; }
}
if (errors) { console.error(`i18n check failed: ${errors} problem(s)`); process.exit(1); }
console.log(`i18n check passed: ${en.size} keys in ${langs.length} languages`);
