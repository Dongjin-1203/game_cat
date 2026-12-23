# 화면 명세 (0단계, 오너 확정 2026-12-23)

웹(Next.js) 기준이다. 데스크톱 1440(왼쪽 메뉴 248 + 상단바 64)이 기본이고, 모바일 375는 리더보드만 확인했다. 와이어프레임: Figma "game_cat 0단계 와이어프레임".

![플레이 묶음: H-01 홈, G-01 게임, G-02 일시정지, R-01 경기 결과](img/play.png)
![계정·기록 묶음: L-01 로그인, L-02 닉네임, S-01 전적, S-02 게스트·빈 상태, V-01 리플레이](img/account.png)
![순위 묶음: LB-01 리더보드, LB-02 게스트, LB-M 모바일](img/leaderboard.png)

## 화면 목록
| 묶음 | ID | 화면 | 명세 | Figma |
|---|---|---|---|---|
| 플레이 | H-01 | 홈 | [H-01](H-01.md) | [1-3](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=1-3) |
| 플레이 | G-01 | 게임(+ G-02 일시정지) | [G-01](G-01.md) | [1-90](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=1-90), [1-123](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=1-123) |
| 플레이 | R-01 | 경기 결과 | [R-01](R-01.md) | [1-167](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=1-167) |
| 계정·기록 | L-01 | 구글 로그인(+ L-02 닉네임) | [L-01](L-01.md) | [7-3](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-3), [7-36](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-36) |
| 계정·기록 | S-01 | 전적(+ S-02 게스트·빈 상태) | [S-01](S-01.md) | [7-67](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-67), [7-217](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-217) |
| 계정·기록 | V-01 | 리플레이 재생 | [V-01](V-01.md) | [7-247](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-247) |
| 순위 | LB-01 | 리더보드(+ LB-02 게스트, LB-M 모바일) | [LB-01](LB-01.md) | [9-3](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=9-3), [9-201](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=9-201), [9-332](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=9-332) |

MVP 제외: 설정, AI 모델 상세, 유저 검색, 행동 복제 데이터 루프 화면, 운영 화면, 진영 선택, 남의 전적·리플레이 보기.

## 이동
- 왼쪽 메뉴: 홈(H-01), 전적(S-01), 리더보드(LB-01).
- H-01 "빠른 대전" 또는 상대 카드 "대전" → G-01 → 경기 끝 → R-01.
- R-01 "다시 하기" → G-01(같은 상대), "다른 상대" → H-01 상대 목록, "홈" → H-01.
- 상단바 "구글로 로그인" → L-01 → (첫 로그인) L-02 → 원래 화면.
- S-01 "리플레이" → V-01 → "← 전적" → S-01.
- LB-01 AI 행 "대전" → G-01(그 상대).

## 시각 테마: B 캔디 아케이드 (오너 확정)
디자인 시스템 토큰 이름은 그대로 쓰고 값만 game_cat 전용 테마로 둔다.

| 토큰 | 값 | 쓰임 |
|---|---|---|
| --background | #fff4e6 | 화면 바탕 |
| --card | #ffffff | 카드, 상단바, 메뉴 |
| --primary / --primary-foreground | #d6246e / #ffffff | 주 버튼(대비 4.84:1) |
| --secondary | #38bdf8 | AI 배지, 게임 하늘 |
| --accent | #bef264 | 공, 승리 배지 바탕 |
| --foreground | #1f1a2e | 글자, 테두리, 그림자 |
| --muted-foreground | #5b5470 | 흐린 글자(흰 바탕 7.1:1) |
| --border | #1f1a2e | 카드·버튼 테두리 2px |

- 하늘(#38bdf8)과 라임(#bef264)은 글자색으로 쓰지 않는다. 글자 바탕에만 쓰고, 그 위 글자는 --foreground로 한다.
- 카드와 버튼: 모서리 12, 테두리 2px, 오른쪽 아래 4px 단색 그림자.
- 글꼴: 제목 Bagel Fat One, 본문 Noto Sans KR.
- 난이도 배지(바탕/글자): 쉬움 #bbf7d0/#14532d, 보통 #fed7aa/#7c2d12, 어려움 #be123c/#ffffff, 최강 #1f1a2e/#ffffff. 모두 AA(4.5:1) 이상.
- 고양이, 공, 코트 그림은 오리지널 에셋으로 따로 만든다. 다른 게임의 이름·캐릭터·그림 스타일을 쓰지 않는다.

## 공통 상태
- 불러오는 중: 내용 자리에 스켈레톤을 보여 준다.
- 불러오기 실패: "불러오지 못했어요"와 "다시 시도" 버튼.
- 처리 중: 버튼을 로딩 상태(aria-busy)로 두고 중복 제출을 막는다.
- 로그인 만료: "로그인이 만료됐어요. 다시 로그인해 주세요"를 보여 주고 L-01을 연다. 게임 중이면 경기를 끝까지 하게 두고 결과 저장 때 다시 로그인을 요청한다.
