// Trained AI opponents published by the ML pipeline (ml/src/volley_ml/export.py).
// manifest.json lists them; each model is an ONNX Q-network run in the browser.
import type { InferenceSession } from "onnxruntime-web";

export type Difficulty = "easy" | "normal" | "hard" | "champion";

export interface ModelEntry {
  id: string;
  name: string;
  difficulty: Difficulty;
  file: string;
  elo: number | null;
  rulesVersion: number;
  obsSize: number;
  numActions: number;
  frameSkip: number;
  temperature: number;
  reactionDelay: number;
  source: string;
}

const MANIFEST_URL = "/models/manifest.json";

export async function fetchManifest(): Promise<ModelEntry[]> {
  try {
    const res = await fetch(MANIFEST_URL, { cache: "no-store" });
    if (!res.ok) return [];
    const data = (await res.json()) as { models?: ModelEntry[] };
    return data.models ?? [];
  } catch {
    return [];
  }
}

let ortPromise: Promise<typeof import("onnxruntime-web/wasm")> | null = null;

/** Loads the WASM runtime once, served from /ort/ (copied by scripts/copy-ort.mjs). */
export function loadOrt() {
  ortPromise ??= import("onnxruntime-web/wasm").then((ort) => {
    ort.env.wasm.wasmPaths = "/ort/";
    ort.env.wasm.numThreads = 1; // threads need cross-origin isolation; the model is tiny anyway
    return ort;
  });
  return ortPromise;
}

const sessions = new Map<string, Promise<InferenceSession>>();

export function loadSession(entry: ModelEntry): Promise<InferenceSession> {
  let s = sessions.get(entry.file);
  if (!s) {
    s = loadOrt().then((ort) => ort.InferenceSession.create(entry.file, { executionProviders: ["wasm"] }));
    s.catch(() => sessions.delete(entry.file));
    sessions.set(entry.file, s);
  }
  return s;
}
