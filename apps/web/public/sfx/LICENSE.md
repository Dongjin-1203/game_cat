# 효과음 출처와 라이선스

| 파일 | 쓰임 | 출처 | 라이선스 |
| --- | --- | --- | --- |
| `hit.wav` | 타격 | `scripts/make_sfx.py`로 직접 합성(노이즈 + 140Hz) | 이 저장소 라이선스(Apache-2.0) |
| `score.wav` | 득점 | `scripts/make_sfx.py`로 직접 합성(880Hz → 1320Hz) | 이 저장소 라이선스(Apache-2.0) |
| `jump.wav` | 점프 | `scripts/make_sfx.py`로 직접 합성(300Hz → 700Hz 스윕) | 이 저장소 라이선스(Apache-2.0) |
| `win.wav` | 승리 | `scripts/make_sfx.py`로 직접 합성(도·미·솔·도 상행) | 이 저장소 라이선스(Apache-2.0) |
| `lose.wav` | 패배 | `scripts/make_sfx.py`로 직접 합성(솔·미·도 하행) | 이 저장소 라이선스(Apache-2.0) |

- 외부 에셋·녹음·AI 생성 소리를 쓰지 않았다. 스크립트가 사인파와 고정 시드 노이즈로 만들므로 다시 실행하면 같은 파일이 나온다.
- 다시 만들기: `cd apps/web && python scripts/make_sfx.py`
- 외부 에셋으로 바꾸면 이 표에 파일마다 출처 URL, 작성자, 라이선스(CC0 등 상업 이용 가능)를 적는다.
