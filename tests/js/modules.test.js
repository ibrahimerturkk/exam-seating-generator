import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { fileData } from "../../exam_seating_generator/web/static/js/api.js";

const STATIC = resolve(dirname(fileURLToPath(import.meta.url)), "../../exam_seating_generator/web/static");
const scripts = readdirSync(join(STATIC, "js"), { recursive: true }).filter(name => name.endsWith(".js"));
const page = readFileSync(join(STATIC, "index.html"), "utf-8");

test("every script can be read, and everything it imports exists", () => {
  assert.ok(scripts.length > 15);
  for (const script of scripts) {
    const path = join(STATIC, "js", script), code = readFileSync(path, "utf-8");
    execFileSync(process.execPath, ["--check", path], { stdio: "pipe" });
    for (const [, names, source] of code.matchAll(/import (?:\{([^}]+)\}|\* as \w+) from "([^"]+)"/g)) {
      const target = resolve(dirname(path), source);
      assert.ok(existsSync(target), `${script} imports ${source}`);
      const exported = readFileSync(target, "utf-8");
      for (const name of names?.split(",").map(part => part.trim()).filter(Boolean) ?? []) {
        assert.match(exported, new RegExp(`export (?:async )?(?:const|function|class) ${name.replace("$", "\\$")}(?!\\w)`), `${script} imports ${name} from ${source}`);
      }
    }
  }
});

test("every part of the page that a script asks for by its ID exists once", () => {
  const ids = [...page.matchAll(/ id="([^"]+)"/g)].map(([, id]) => id);
  assert.equal(new Set(ids).size, ids.length);
  for (const script of scripts) {
    const code = readFileSync(join(STATIC, "js", script), "utf-8");
    for (const [, id] of code.matchAll(/(?:\$|setText|openDialog)\("([\w-]+)"/g)) {
      assert.ok(ids.includes(id), `${script} asks for #${id}`);
    }
  }
});

test("files are sent as their original bytes", async () => {
  const windows = new Uint8Array([0x44, 0x6f, 0xf0, 0x61, 0x6e]); // Doğan in Windows-1254
  assert.equal(await fileData(new Blob([windows])), Buffer.from(windows).toString("base64"));
  const large = new Uint8Array(20000).map((_, i) => i % 256);
  assert.equal(await fileData(new Blob([large])), Buffer.from(large).toString("base64"));
});
