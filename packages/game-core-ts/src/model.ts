// Trained AI opponents: a score network (MLP: observation -> one score per
// action, DQN Q-values or PPO logits) and the controller that plays it.
// Moved here from the web app so the browser and the Python port
// (game_core_py/src/volley_core/model.py) share one reference; the server
// re-runs the Python port to check the AI inputs of an uploaded replay, so any
// change to the arithmetic below must be made in both and pass the parity
// fixtures (npm run model-parity).
//
// Arithmetic, fixed on purpose:
// - observations and weights are float32 (Float32Array);
// - each output sums `bias + w[0]*x[0] + w[1]*x[1] + ...` in that order in
//   float64 (JS numbers; float32 x float32 is exact in float64), then rounds
//   the sum to float32 when it is stored;
// - ReLU (`sum > 0 ? sum : 0`) between layers, none after the last;
// - argmax keeps the lowest index on ties.
import { PHASE_PAUSE } from "./constants.ts";
import type { GameState } from "./core.ts";
import { actionToInput, mirrorInput, observe } from "./observe.ts";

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

  /**
   * `buf` is the `.bin` file written by ml/src/volley_ml/export.py: little-endian
   * float32, per layer the weights [out][in] row-major, then the bias.
   */
  static fromBuffer(buf: ArrayBuffer, shape: [number, number][]): ScoreNetwork {
    const data = new Float32Array(buf); // all supported platforms are little-endian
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

/**
 * Highest score, lowest index on ties, when `temperature` <= 0. Otherwise a
 * sample from softmax(scores / temperature) drawn with `random` (uniform in
 * [0, 1)); the core has no global random state, so the caller must pass it.
 */
export function chooseAction(scores: ArrayLike<number>, temperature: number, random?: () => number): number {
  let best = 0;
  for (let i = 1; i < scores.length; i++) if (scores[i] > scores[best]) best = i;
  if (temperature <= 0) return best;
  if (!random) throw new Error("temperature > 0 needs a random source");
  let sum = 0;
  const p = Array.from(scores, (v) => {
    const e = Math.exp((v - scores[best]) / temperature);
    sum += e;
    return e;
  });
  let r = random() * sum;
  for (let i = 0; i < p.length; i++) {
    r -= p[i];
    if (r <= 0) return i;
  }
  return best;
}

export interface ModelAgentOptions {
  frameSkip: number;
  temperature: number;
  reactionDelay: number;
  /** Required when temperature > 0. */
  random?: () => number;
}

/**
 * Plays a score network like the training env: decides every `frameSkip`
 * frames from the mirrored observation, restarting the cycle at each serve;
 * a decision applies on the frame it is made. Difficulty knobs
 * (docs/design.md 4-2): `reactionDelay` frames of stale observations and
 * softmax `temperature` (0 = greedy). Call next() once per frame, before step().
 */
export class ModelAgent {
  private readonly net: ScoreNetwork;
  private readonly opts: ModelAgentOptions;
  private action = 0;
  private counter = 0;
  private history: number[][] = [];

  constructor(net: ScoreNetwork, opts: ModelAgentOptions) {
    this.net = net;
    this.opts = opts;
  }

  /** Absolute IN_* bitmask for `side` this frame. */
  next(state: GameState, side: number): number {
    this.history.push(observe(state, side));
    if (this.history.length > this.opts.reactionDelay + 1) this.history.shift();
    if (state.phase === PHASE_PAUSE) {
      // Inputs are ignored between points; the training env skips these frames.
      this.counter = 0;
      return 0;
    }
    if (this.counter % this.opts.frameSkip === 0) {
      this.action = chooseAction(this.net.forward(this.history[0]), this.opts.temperature, this.opts.random);
    }
    this.counter += 1;
    return mirrorInput(actionToInput(this.action), side);
  }
}
