"""효과음 5개(타격, 득점, 점프, 승리, 패배)를 직접 합성해 WAV로 만든다.

외부 에셋을 쓰지 않고 이 스크립트가 사인파·노이즈로 소리를 만든다. 결과물은 이 저장소의 작품이고
출처와 라이선스는 `public/sfx/LICENSE.md`에 적는다. 같은 입력이면 같은 파일이 나온다(난수 시드 고정).

실행(apps/web에서): python scripts/make_sfx.py
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

RATE = 22050
OUT_DIR = Path(__file__).resolve().parent.parent / "public" / "sfx"


def envelope(i: int, n: int, attack: float = 0.01, release: float = 0.6) -> float:
    """빠르게 올라가고 지수로 줄어드는 음량 곡선."""
    t = i / RATE
    a = min(1.0, t / attack) if attack > 0 else 1.0
    return a * math.exp(-t / max(release * n / RATE, 1e-6) * 3)


def tone(freqs: list[tuple[float, float]], volume: float = 0.5) -> list[float]:
    """(주파수 Hz, 길이 초) 음을 차례로 이어 붙인다."""
    samples: list[float] = []
    for freq, seconds in freqs:
        n = int(RATE * seconds)
        for i in range(n):
            s = math.sin(2 * math.pi * freq * i / RATE) + 0.3 * math.sin(4 * math.pi * freq * i / RATE)
            samples.append(volume * envelope(i, n) * s / 1.3)
    return samples


def sweep(f0: float, f1: float, seconds: float, volume: float = 0.5) -> list[float]:
    """주파수가 f0에서 f1로 바뀌는 음(점프)."""
    n = int(RATE * seconds)
    phase = 0.0
    out = []
    for i in range(n):
        f = f0 + (f1 - f0) * i / n
        phase += 2 * math.pi * f / RATE
        out.append(volume * envelope(i, n, release=0.9) * math.sin(phase))
    return out


def hit() -> list[float]:
    """타격: 짧은 노이즈 + 낮은 퉁 소리."""
    rng = random.Random(30)
    n = int(RATE * 0.12)
    out = []
    for i in range(n):
        noise = rng.uniform(-1, 1) * math.exp(-i / (RATE * 0.015))
        thump = math.sin(2 * math.pi * 140 * i / RATE) * math.exp(-i / (RATE * 0.04))
        out.append(0.45 * noise + 0.55 * thump)
    return out


def write(name: str, samples: list[float]) -> None:
    path = OUT_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32000)) for s in samples))
    print(f"생성: {path.name} ({len(samples) / RATE:.2f}초)")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write("hit", hit())
    write("score", tone([(880, 0.08), (1320, 0.16)]))
    write("jump", sweep(300, 700, 0.14))
    write("win", tone([(523, 0.12), (659, 0.12), (784, 0.12), (1047, 0.35)]))
    write("lose", tone([(392, 0.18), (330, 0.18), (262, 0.4)], volume=0.4))


if __name__ == "__main__":
    main()
