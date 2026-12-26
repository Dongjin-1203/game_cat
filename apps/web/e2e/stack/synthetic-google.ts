import type { BrowserContext } from "@playwright/test";

/**
 * 구글 로그인 스크립트를 가짜로 바꾼다. 구글에는 요청이 나가지 않고, 단추를 누르면 바로 합성 토큰을 준다.
 * 토큰은 compose.e2e.yaml로 띄운 API만 받아들인다(api_app.py).
 */
export async function useSyntheticGoogle(context: BrowserContext, account: string) {
  await context.route("https://accounts.google.com/**", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: `
        let callback;
        window.google = { accounts: { id: {
          initialize: (options) => { callback = options.callback; },
          renderButton: (parent) => {
            const button = document.createElement("div");
            button.setAttribute("role", "button");
            button.addEventListener("click", () => callback({ credential: ${JSON.stringify(`ok:${account}`)} }));
            parent.append(button);
          },
        } } };`,
    }),
  );
}

// 모음을 뺀 글자만 쓴다. 영문 닉네임 예약어(ai, admin, gamecat)는 모두 모음이 있어서 섞여 나올 수 없다.
const ID_CHARS = "0123456789bcdfghjkmnpqrstvwxz";

/** 실행할 때마다 새 합성 계정과 닉네임. 같은 DB로 여러 번 돌려도 겹치지 않고, 예약어가 들어가지 않는다. */
export function newAccount() {
  const id = Array.from({ length: 8 }, () => ID_CHARS[Math.floor(Math.random() * ID_CHARS.length)]).join("");
  return { account: `e2e-${id}`, nickname: `냥${id}` };
}
