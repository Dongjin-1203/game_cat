# 화면 명세 (0단계, 오너 확정 2026-12-23)

웹(Next.js) 기준이다. 데스크톱은 상단 간판(높이 76)과 본문 최대 폭 1280(좌우 여백 40 포함)이 기본이고, 모바일 375는 홈(H-01)과 리더보드를 확인했다. 와이어프레임: Figma "game_cat 0단계 와이어프레임".

![플레이 묶음: H-01 홈, G-01 게임, G-02 일시정지, R-01 경기 결과](img/play.png)
![계정·기록 묶음: L-01 로그인, L-02 닉네임, S-01 전적, S-02 게스트·빈 상태, V-01 리플레이](img/account.png)
![순위 묶음: LB-01 리더보드, LB-02 게스트, LB-M 모바일](img/leaderboard.png)

캡처 속 H-01 홈, 왼쪽 메뉴와 상단바, L-01의 개인정보 안내 문구는 예전 것이다. 지금 화면은 [H-01](H-01.md), 아래 "상단 간판", [L-01](L-01.md)을 따른다(#43, #52).

## 화면 목록
| 묶음 | ID | 화면 | 명세 | Figma |
|---|---|---|---|---|
| 플레이 | H-01 | 홈(+ H-01a 상대 고르기) | [H-01](H-01.md) | [34-548](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=34-548), [34-717](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=34-717) |
| 플레이 | G-01 | 게임(+ G-02 일시정지) | [G-01](G-01.md) | [1-90](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=1-90), [1-123](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=1-123) |
| 플레이 | R-01 | 경기 결과 | [R-01](R-01.md) | [1-167](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=1-167) |
| 계정·기록 | L-01 | 구글 로그인(+ L-02 닉네임) | [L-01](L-01.md) | [7-3](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-3), [7-36](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-36) |
| 계정·기록 | S-01 | 전적(+ S-02 게스트·빈 상태) | [S-01](S-01.md) | [7-67](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-67), [7-217](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-217) |
| 계정·기록 | V-01 | 리플레이 재생 | [V-01](V-01.md) | [7-247](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=7-247) |
| 계정·기록 | A-01 | 계정 관리(기록 삭제, 계정 삭제) | [A-01](A-01.md) | 없음 |
| 순위 | LB-01 | 리더보드(+ LB-02 게스트, LB-M 모바일) | [LB-01](LB-01.md) | [9-3](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=9-3), [9-201](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=9-201), [9-332](https://www.figma.com/design/NPGp1Zn8FFAYBkIv4ZqKMr?node-id=9-332) |
| 공통 | P-01 | 개인정보 처리방침 | [P-01](P-01.md) | 없음 |

MVP 제외: 설정, AI 모델 상세, 유저 검색, 행동 복제 데이터 루프 화면, 운영 화면, 진영 선택, 남의 전적·리플레이 보기.

## 이동
- 상단 간판: 홈(H-01), 전적(S-01), 리더보드(LB-01).
- H-01 "한 판 시작!" → G-01 → 경기 끝 → R-01.
- R-01 "다시 하기" → G-01(같은 상대), "다른 상대" → H-01("상대 바꾸기"에 초점), "홈" → H-01.
- 간판 "로그인" → L-01 → (첫 로그인) L-02 → 원래 화면.
- S-01 "리플레이" → V-01 → "← 전적" → S-01.
- LB-01 AI 행 "대전" → G-01(그 상대).

## 상단 간판 (공통)
- G-01·V-01을 뺀 모든 화면 위에 화면 폭 전체로 둔다. 바탕 `--primary`, 아래 선 3px. 왼쪽 메뉴와 상단바는 없앴다(#52).
- 왼쪽: 로고(고양이 얼굴과 배구공)와 서비스 이름 "고양이 오락실 한판하냥". 누르면 H-01.
- 가운데: 탭 홈·전적·리더보드(아이콘 발바닥·배구공·트로피 + 글자). 지금 화면은 흰 바탕과 테두리로 표시하고 `aria-current="page"`를 단다.
- 오른쪽: 게스트는 "로그인". 회원은 내 고양이 얼굴과 닉네임이고, 누르면 "계정 관리"(A-01)와 "로그아웃" 메뉴가 열린다.
- 1024 미만은 서비스 이름을 숨기고 로고만 둔다. 768 미만은 탭 글자를 아이콘 아래에 작게(12px) 둔다.

## 시각 테마: B 캔디 아케이드 (오너 확정)
디자인 시스템 토큰 이름은 그대로 쓰고 값만 game_cat 전용 테마로 둔다.

| 토큰 | 값 | 쓰임 |
|---|---|---|
| --background | #fff4e6 | 화면 바탕 |
| --card | #ffffff | 카드, 팝업 |
| --primary / --primary-foreground | #d6246e / #ffffff | 상단 간판, 주 버튼(대비 4.84:1) |
| --secondary | #38bdf8 | AI 배지, 게임 하늘 |
| --accent | #bef264 | 공, 승리 배지 바탕 |
| --foreground | #1f1a2e | 글자, 테두리, 그림자 |
| --muted-foreground | #5b5470 | 흐린 글자(흰 바탕 7.1:1) |
| --border | #1f1a2e | 카드·버튼 테두리 2px |
| --ring | #1f1a2e | 포커스 링 2px |
| --destructive | #be123c | 위험 동작 |
| --input | #1f1a2e | 입력 테두리 |
| --muted | #ffe4ef | 흐린 바탕, 패배 배지 바탕 |

- 하늘(#38bdf8)과 라임(#bef264)은 글자색으로 쓰지 않는다. 글자 바탕에만 쓰고, 그 위 글자는 --foreground로 한다.
- --primary(#d6246e)는 --background 위 글자색으로 쓰지 않는다(4.46:1).
- 비활성: 투명도 50%와 커서 금지(not-allowed).
- 카드와 버튼: 모서리 12, 테두리 2px, 오른쪽 아래 4px 단색 그림자.
- 글꼴: 제목 Bagel Fat One, 본문 Noto Sans KR.
- 난이도 배지(바탕/글자): 초급 AI(`easy`) #bbf7d0/#14532d, 중급 AI(`normal`) #fed7aa/#7c2d12, 고급 AI(`hard`) #be123c/#ffffff, 최강 AI(`champion`) #1f1a2e/#ffffff. 모두 AA(4.5:1) 이상.
- 고양이, 공, 코트 그림은 오리지널 에셋으로 따로 만든다. 다른 게임의 이름·캐릭터·그림 스타일을 쓰지 않는다.

## 공통 상태
- 불러오는 중: 내용 자리에 스켈레톤을 보여 준다.
- 불러오기 실패: "불러오지 못했어요"와 "다시 시도" 버튼.
- 처리 중: 버튼을 로딩 상태(aria-busy)로 두고 중복 제출을 막는다.
- 로그인 만료: "로그인이 만료됐어요. 다시 로그인해 주세요"를 보여 주고 L-01을 연다. 게임 중이면 경기를 끝까지 하게 두고, R-01 결과 카드를 보여 준 뒤 그 위에 L-01을 연다. 다시 로그인하면 결과 저장을 자동으로 다시 한다. L-01에서 "취소"하면 결과를 이 브라우저에 보관하고 다음 로그인 때 저장한다. 버리지 않는다.
- 키보드가 없는 기기(입력 장치로만 판정: `(any-pointer: fine)`이 없고 `(pointer: coarse)`인 경우. 화면 폭으로는 판정하지 않는다): H-01의 "한 판 시작!", LB-01의 "대전", S-01의 "빠른 대전" 버튼을 비활성으로 두고 "게임은 키보드가 있는 컴퓨터에서 할 수 있어요"를 보여 준다. G-01로 직접 들어와도 같은 안내와 H-01로 가는 버튼을 보여 준다. V-01 리플레이는 화면의 버튼으로 조작할 수 있으므로 그대로 볼 수 있다.
- 접근성: 모달(H-01a, L-01, L-02, G-02, R-01)은 role=dialog를 쓰고, 열릴 때 주 버튼(H-01a는 지금 상대 카드)에 포커스를 두고, 포커스를 가두고, 닫힌 뒤 포커스를 돌려준다. Canvas가 방향키와 Space를 받을 때는 페이지 스크롤을 막는다.
