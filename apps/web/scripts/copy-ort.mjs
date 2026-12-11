// Copies the onnxruntime-web WASM runtime into public/ort so the browser loads it
// from our own origin (no CDN). Runs before `dev` and `build`.
import { copyFileSync, mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const distDir = dirname(require.resolve("onnxruntime-web/ort-wasm-simd-threaded.wasm"));
const outDir = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "ort");
mkdirSync(outDir, { recursive: true });
for (const file of ["ort-wasm-simd-threaded.wasm", "ort-wasm-simd-threaded.mjs"]) {
  copyFileSync(join(distDir, file), join(outDir, file));
}
console.log(`copied onnxruntime-web runtime to ${outDir}`);
