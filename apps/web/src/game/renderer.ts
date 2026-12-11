// Canvas renderer for Volley Cat. Original art drawn with shapes:
// two cats, a yarn ball, a beach court. Logical size 800 x 450 px.
import {
  BALL_R,
  COURT_W,
  GROUND_Y,
  NET_HALF_W,
  NET_TOP,
  NET_X,
  PLAYER_R,
  PS_AIR,
  PS_DIVE,
  SCALE,
  type GameState,
  type Player,
} from "@game-cat/volley-core";

export const VIEW_W = COURT_W / SCALE; // 800
export const VIEW_H = 450;
const GROUND = GROUND_Y / SCALE; // 400

const COLORS = {
  skyTop: "#bfdbfe",
  skyBottom: "#eff6ff",
  sand: "#f5deb3",
  sandEdge: "#e7c98f",
  net: "#334155",
  netCap: "#f8fafc",
  yarn: "#f97316",
  yarnLine: "#c2410c",
  eye: "#0a0a0a",
  nose: "#f472b6",
};

/** Per-side cat colors: [body, ear inner]. Human cat uses the primary blue. */
export const CAT_COLORS: Record<"human" | "ai", [string, string]> = {
  human: ["#2563eb", "#93c5fd"],
  ai: ["#525252", "#d4d4d4"],
};

function px(v: number): number {
  return v / SCALE;
}

function drawBackground(ctx: CanvasRenderingContext2D): void {
  const sky = ctx.createLinearGradient(0, 0, 0, GROUND);
  sky.addColorStop(0, COLORS.skyTop);
  sky.addColorStop(1, COLORS.skyBottom);
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, VIEW_W, GROUND);

  ctx.fillStyle = COLORS.sand;
  ctx.fillRect(0, GROUND, VIEW_W, VIEW_H - GROUND);
  ctx.fillStyle = COLORS.sandEdge;
  ctx.fillRect(0, GROUND, VIEW_W, 3);
}

function drawNet(ctx: CanvasRenderingContext2D): void {
  const x = px(NET_X - NET_HALF_W);
  const w = px(NET_HALF_W * 2);
  const top = px(NET_TOP);
  ctx.fillStyle = COLORS.net;
  ctx.fillRect(x, top, w, GROUND - top);
  ctx.fillStyle = COLORS.netCap;
  ctx.fillRect(x - 2, top - 4, w + 4, 6);
}

function drawCat(
  ctx: CanvasRenderingContext2D,
  p: Player,
  facing: 1 | -1,
  colors: [string, string],
  ballX: number,
): void {
  const r = px(PLAYER_R);
  const cx = px(p.x);
  let cy = px(p.y);
  let sx = 1;
  let sy = 1;
  if (p.state === PS_DIVE) {
    sx = 1.3;
    sy = 0.65;
    cy += r * 0.35;
  } else if (p.state === PS_AIR) {
    sy = 1.05;
  }

  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(sx, sy);

  // tail
  ctx.strokeStyle = colors[0];
  ctx.lineWidth = 7;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(-facing * r * 0.7, r * 0.5);
  ctx.quadraticCurveTo(-facing * r * 1.5, r * 0.3, -facing * r * 1.2, -r * 0.5);
  ctx.stroke();

  // ears
  for (const e of [-1, 1]) {
    ctx.fillStyle = colors[0];
    ctx.beginPath();
    ctx.moveTo(e * r * 0.25, -r * 0.8);
    ctx.lineTo(e * r * 0.85, -r * 1.25);
    ctx.lineTo(e * r * 0.85, -r * 0.35);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = colors[1];
    ctx.beginPath();
    ctx.moveTo(e * r * 0.42, -r * 0.78);
    ctx.lineTo(e * r * 0.75, -r * 1.05);
    ctx.lineTo(e * r * 0.75, -r * 0.55);
    ctx.closePath();
    ctx.fill();
  }

  // body
  ctx.fillStyle = colors[0];
  ctx.beginPath();
  ctx.arc(0, 0, r, 0, Math.PI * 2);
  ctx.fill();

  // face: eyes follow the ball horizontally
  const look = Math.max(-1, Math.min(1, (ballX - cx) / 200));
  ctx.fillStyle = "#ffffff";
  for (const e of [-1, 1]) {
    ctx.beginPath();
    ctx.arc(e * r * 0.35 + facing * r * 0.1, -r * 0.2, r * 0.2, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.fillStyle = COLORS.eye;
  for (const e of [-1, 1]) {
    ctx.beginPath();
    ctx.arc(e * r * 0.35 + facing * r * 0.1 + look * r * 0.08, -r * 0.2, r * 0.1, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.fillStyle = COLORS.nose;
  ctx.beginPath();
  ctx.arc(facing * r * 0.1, r * 0.08, r * 0.08, 0, Math.PI * 2);
  ctx.fill();

  // whiskers
  ctx.strokeStyle = "#ffffffcc";
  ctx.lineWidth = 1.5;
  for (const e of [-1, 1]) {
    for (const dy of [0.05, 0.2]) {
      ctx.beginPath();
      ctx.moveTo(facing * r * 0.1 + e * r * 0.2, r * (0.1 + dy));
      ctx.lineTo(facing * r * 0.1 + e * r * 0.75, r * dy);
      ctx.stroke();
    }
  }
  ctx.restore();
}

function drawYarn(ctx: CanvasRenderingContext2D, state: GameState): void {
  const r = px(BALL_R);
  const x = px(state.ball.x);
  const y = px(state.ball.y);
  const angle = (state.ball.x / SCALE / r) % (Math.PI * 2);

  // shadow on the sand
  ctx.fillStyle = "#00000022";
  ctx.beginPath();
  ctx.ellipse(x, GROUND + 4, r * (0.5 + (y / GROUND) * 0.5), 4, 0, 0, Math.PI * 2);
  ctx.fill();

  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.fillStyle = COLORS.yarn;
  ctx.beginPath();
  ctx.arc(0, 0, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = COLORS.yarnLine;
  ctx.lineWidth = 2;
  for (const k of [-0.5, 0, 0.5]) {
    ctx.beginPath();
    ctx.ellipse(0, k * r, r * 0.95, r * 0.35, 0.4, 0, Math.PI * 2);
    ctx.stroke();
  }
  // loose thread
  ctx.beginPath();
  ctx.moveTo(r * 0.7, r * 0.7);
  ctx.quadraticCurveTo(r * 1.3, r * 1.1, r * 1.1, r * 1.5);
  ctx.stroke();
  ctx.restore();
}

export interface RenderOptions {
  humanSide: number;
}

export function render(ctx: CanvasRenderingContext2D, state: GameState, opts: RenderOptions): void {
  drawBackground(ctx);
  drawNet(ctx);
  const ballX = px(state.ball.x);
  state.players.forEach((p, side) => {
    const colors = side === opts.humanSide ? CAT_COLORS.human : CAT_COLORS.ai;
    drawCat(ctx, p, side === 0 ? 1 : -1, colors, ballX);
  });
  drawYarn(ctx, state);
}
