// Trained AI opponents published by the ML pipeline (ml/src/volley_ml/export.py).
// manifest.json lists them. Each model is a score network, an MLP mapping an
// observation to one score per action: the Q-values of a DQN or the policy
// logits of a PPO actor (`algo`). Its weights were extracted from its ONNX
// export and verified against onnxruntime at deploy time. Evaluating it here keeps decisions synchronous and frame-exact,
// like the training env, with no WASM runtime to download.
import { NUM_ACTIONS, OBS_SIZE, RULES_VERSION } from "@game-cat/volley-core";

export type Difficulty = "easy" | "normal" | "hard" | "champion";

/** What the scores are: Q-values (dqn) or policy logits (ppo). Both pick actions the same way. */
export type Algo = "dqn" | "ppo";

export interface ModelEntry {
  id: string;
  name: string;
  difficulty: Difficulty;
  /** Missing in manifests written before PPO: read as "dqn". */
  algo?: Algo;
  file: string;
  /** [in, out] per layer; ReLU between layers, none after the last. */
  layers: [number, number][];
  elo: number | null;
  rulesVersion: number;
  obsSize: number;
  numActions: number;
  frameSkip: number;
  /** softmax(scores / temperature); 0 = argmax. For ppo, 1 is the trained policy. */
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
    // Skip models trained for a different observation layout or rule set.
    return (data.models ?? []).filter(
      (m) =>
        Array.isArray(m.layers) &&
        m.obsSize === OBS_SIZE &&
        m.numActions === NUM_ACTIONS &&
        m.rulesVersion === RULES_VERSION,
    );
  } catch {
    return [];
  }
}

interface Layer {
  nIn: number;
  nOut: number;
  /** [out][in] row-major */
  w: Float32Array;
  b: Float32Array;
}

export class ScoreNetwork {
  private readonly layers: Layer[];
  private readonly bufA: Float32Array;
  private readonly bufB: Float32Array;

  constructor(layers: Layer[]) {
    this.layers = layers;
    const width = Math.max(...layers.map((l) => Math.max(l.nIn, l.nOut)));
    this.bufA = new Float32Array(width);
    this.bufB = new Float32Array(width);
  }

  static fromBuffer(buf: ArrayBuffer, shape: [number, number][]): ScoreNetwork {
    const data = new Float32Array(buf); // little-endian file; all browser platforms are little-endian
    const layers: Layer[] = [];
    let off = 0;
    for (const [nIn, nOut] of shape) {
      const w = data.subarray(off, off + nIn * nOut);
      off += nIn * nOut;
      const b = data.subarray(off, off + nOut);
      off += nOut;
      layers.push({ nIn, nOut, w, b });
    }
    if (off !== data.length) throw new Error(`weights size ${data.length} does not match layers (${off})`);
    return new ScoreNetwork(layers);
  }

  /** Action scores for one observation (the returned array is reused between calls). */
  forward(obs: ArrayLike<number>): Float32Array {
    let x = this.bufA;
    let y = this.bufB;
    for (let i = 0; i < obs.length; i++) x[i] = obs[i];
    for (let li = 0; li < this.layers.length; li++) {
      const { nIn, nOut, w, b } = this.layers[li];
      const last = li === this.layers.length - 1;
      for (let o = 0; o < nOut; o++) {
        let sum = b[o];
        const row = o * nIn;
        for (let k = 0; k < nIn; k++) sum += w[row + k] * x[k];
        y[o] = last || sum > 0 ? sum : 0;
      }
      [x, y] = [y, x];
    }
    return x.subarray(0, this.layers[this.layers.length - 1].nOut);
  }
}

const networks = new Map<string, Promise<ScoreNetwork>>();

export function loadNetwork(entry: ModelEntry): Promise<ScoreNetwork> {
  let p = networks.get(entry.file);
  if (!p) {
    p = fetch(entry.file)
      .then((res) => {
        if (!res.ok) throw new Error(`failed to load ${entry.file}: ${res.status}`);
        return res.arrayBuffer();
      })
      .then((buf) => ScoreNetwork.fromBuffer(buf, entry.layers));
    p.catch(() => networks.delete(entry.file));
    networks.set(entry.file, p);
  }
  return p;
}
