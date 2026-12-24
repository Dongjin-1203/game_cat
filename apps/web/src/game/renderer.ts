// 코트 그리기(G-01, V-01 공통). 게임 코어 상태만 보고 그리며, 상태를 바꾸지 않는다.
// 코트 좌표는 800×400px(발밑 바닥선이 y=400)이고, 화면이 더 넓으면 하늘과 바닥만 이어 그린다.
import {
  BALL_R,
  COURT_W,
  type GameState,
  GROUND_Y,
  NET_HALF_W,
  NET_TOP,
  NET_X,
  PLAYER_R,
  type Player,
  PS_AIR,
  PS_DIVE,
  SCALE,
} from "@game-cat/volley-core";

import type { Difficulty } from "@/lib/api/types";

const px = (value: number) => value / SCALE;
const WIDTH = px(COURT_W);
const GROUND = px(GROUND_Y);
/** 바닥선 아래로 보이는 모래 높이 */
const FLOOR_HEIGHT = 60;
const HEIGHT = GROUND + FLOOR_HEIGHT;

// globals.css의 토큰과 같은 색(--foreground, --court-sky, --court-floor, --card)
const INK = "#1f1a2e";
const SKY = "#bae6fd";
const FLOOR = "#fde68a";
const NET_CAP = "#ffffff";
const FALLBACK = "#9bdcff";

/** 그림 안에서 몸통이 차지하는 자리. 몸통 폭을 코어의 몸통 원(지름 72px)에, 발끝을 원 아래 끝에 맞춘다. */
interface Sprite {
  src: string;
  size: number;
  bodyWidth: number;
  centerX: number;
  feetY: number;
}

const PLAYER_SPRITE: Sprite = { src: "/art/player-cat-stand.svg", size: 200, bodyWidth: 100, centerX: 100, feetY: 173 };
const aiSprite = (difficulty: Difficulty): Sprite => ({
  src: `/art/ai-cat-${difficulty}.svg`,
  size: 160,
  bodyWidth: 96,
  centerX: 80,
  feetY: 150,
});
const BALL_SRC = "/art/ball.svg";
/** 공 그림은 80 가운데 지름 76(테두리 포함)이다. */
const BALL_IMAGE_RATIO = 80 / 76;

export class CourtRenderer {
  private readonly images = new Map<string, HTMLImageElement>();
  private readonly ai: Sprite;

  /** `onReady`: 그림을 받을 때마다 부른다(멈춰 있는 화면도 다시 그리게). */
  constructor(difficulty: Difficulty, onReady: () => void) {
    this.ai = aiSprite(difficulty);
    for (const src of [PLAYER_SPRITE.src, this.ai.src, BALL_SRC]) {
      const image = new Image();
      image.onload = onReady;
      image.src = src;
      this.images.set(src, image);
    }
  }

  draw(canvas: HTMLCanvasElement, state: GameState): void {
    const ctx = canvas.getContext("2d");
    if (!ctx || canvas.width === 0 || canvas.height === 0) return;
    const scale = Math.min(canvas.width / WIDTH, canvas.height / HEIGHT);
    const left = (canvas.width - WIDTH * scale) / 2;
    const top = canvas.height - HEIGHT * scale;
    ctx.setTransform(scale, 0, 0, scale, left, top);
    // 화면 전체를 코트 좌표로 바꾼 범위
    const x0 = -left / scale;
    const y0 = -top / scale;
    const fullWidth = canvas.width / scale;

    ctx.fillStyle = SKY;
    ctx.fillRect(x0, y0, fullWidth, GROUND - y0);
    ctx.fillStyle = FLOOR;
    ctx.fillRect(x0, GROUND, fullWidth, FLOOR_HEIGHT);
    this.drawWalls(ctx, x0, y0, fullWidth);
    ctx.fillStyle = INK;
    ctx.fillRect(x0, GROUND, fullWidth, 2);

    this.drawShadows(ctx, state);
    this.drawNet(ctx);
    this.drawCat(ctx, state.players[0], PLAYER_SPRITE, false);
    this.drawCat(ctx, state.players[1], this.ai, true);
    this.drawBall(ctx, state);
  }

  /** 공이 튕기는 양 끝. 바깥쪽은 어둡게 해 코트가 어디까지인지 보인다. */
  private drawWalls(ctx: CanvasRenderingContext2D, x0: number, y0: number, fullWidth: number): void {
    if (x0 >= -1) return;
    ctx.fillStyle = "rgb(31 26 46 / 12%)";
    ctx.fillRect(x0, y0, -x0, HEIGHT - y0);
    ctx.fillRect(WIDTH, y0, x0 + fullWidth - WIDTH, HEIGHT - y0);
    ctx.fillStyle = INK;
    ctx.fillRect(-2, y0, 2, GROUND - y0);
    ctx.fillRect(WIDTH, y0, 2, GROUND - y0);
  }

  private drawShadows(ctx: CanvasRenderingContext2D, state: GameState): void {
    ctx.fillStyle = "rgb(31 26 46 / 18%)";
    const shadow = (x: number, radius: number) => {
      ctx.beginPath();
      ctx.ellipse(px(x), GROUND + 6, radius, 5, 0, 0, Math.PI * 2);
      ctx.fill();
    };
    for (const player of state.players) shadow(player.x, px(PLAYER_R) * 0.8);
    shadow(state.ball.x, px(BALL_R) * (0.5 + (0.5 * Math.max(0, px(state.ball.y))) / GROUND));
  }

  private drawNet(ctx: CanvasRenderingContext2D): void {
    const x = px(NET_X - NET_HALF_W);
    const top = px(NET_TOP);
    ctx.fillStyle = INK;
    ctx.fillRect(x, top, px(NET_HALF_W * 2), GROUND - top);
    ctx.fillStyle = NET_CAP;
    ctx.fillRect(x + 2, top + 2, px(NET_HALF_W * 2) - 4, 10);
  }

  private drawCat(ctx: CanvasRenderingContext2D, player: Player, sprite: Sprite, flipped: boolean): void {
    const radius = px(PLAYER_R);
    ctx.save();
    ctx.translate(px(player.x), px(player.y) + radius);
    if (player.state === PS_DIVE) {
      ctx.rotate(player.diveDir * 0.35);
      ctx.scale(1.15, 0.75);
    } else if (player.state === PS_AIR) {
      ctx.scale(0.97, 1.04);
    }
    if (flipped) ctx.scale(-1, 1);
    const image = this.images.get(sprite.src);
    if (image?.complete && image.naturalWidth > 0) {
      const scale = (radius * 2) / sprite.bodyWidth;
      ctx.drawImage(image, -sprite.centerX * scale, -sprite.feetY * scale, sprite.size * scale, sprite.size * scale);
    } else {
      this.fillCircle(ctx, 0, -radius, radius);
    }
    ctx.restore();
  }

  private drawBall(ctx: CanvasRenderingContext2D, { ball }: GameState): void {
    const radius = px(BALL_R);
    ctx.save();
    ctx.translate(px(ball.x), px(ball.y));
    ctx.rotate(px(ball.x) / radius);
    const image = this.images.get(BALL_SRC);
    if (image?.complete && image.naturalWidth > 0) {
      const size = radius * 2 * BALL_IMAGE_RATIO;
      ctx.drawImage(image, -size / 2, -size / 2, size, size);
    } else {
      this.fillCircle(ctx, 0, 0, radius);
    }
    ctx.restore();
  }

  /** 그림을 받기 전에는 코어의 판정 원을 그대로 그린다. */
  private fillCircle(ctx: CanvasRenderingContext2D, x: number, y: number, radius: number): void {
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = FALLBACK;
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = INK;
    ctx.stroke();
  }
}
