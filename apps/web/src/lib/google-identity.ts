// 구글 로그인(Google Identity Services). 화면 단추는 우리 것을 쓰고, 누르면 구글이 만든 단추를 대신 눌러 창을 연다.
// 받은 ID 토큰은 저장하지 않고 바로 API로 보낸다.
const SCRIPT_URL = "https://accounts.google.com/gsi/client";

interface GoogleIdentity {
  initialize(options: { client_id: string; callback: (response: { credential?: string }) => void; ux_mode: "popup" }): void;
  renderButton(parent: HTMLElement, options: { type: "standard" }): void;
}

declare global {
  interface Window {
    google?: { accounts?: { id?: GoogleIdentity } };
  }
}

let script: Promise<GoogleIdentity> | null = null;
let onCredential: (idToken: string | null) => void = () => {};

function loadScript(): Promise<GoogleIdentity> {
  script ??= new Promise<GoogleIdentity>((resolve, reject) => {
    const clientId = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID;
    if (!clientId) throw new Error("NEXT_PUBLIC_GOOGLE_CLIENT_ID is not set");
    const element = document.createElement("script");
    element.src = SCRIPT_URL;
    element.async = true;
    element.onerror = () => {
      element.remove();
      reject(new Error("google script failed to load"));
    };
    element.onload = () => {
      const identity = window.google?.accounts?.id;
      if (!identity) return reject(new Error("google script is not available"));
      identity.initialize({
        client_id: clientId,
        ux_mode: "popup",
        callback: ({ credential }) => onCredential(credential ?? null),
      });
      resolve(identity);
    };
    document.head.append(element);
  }).catch((error: unknown) => {
    // 다음에 다시 받을 수 있게 실패는 기억하지 않는다.
    script = null;
    throw error;
  });
  return script;
}

export interface GoogleSignIn {
  /** 구글 창을 연다. 구글을 불러오지 못했으면 실패한다. */
  open(): Promise<void>;
}

/** `host` 안에 구글 단추를 준비한다. ID 토큰을 받으면(없으면 null) `handler`를 부른다. */
export function prepareGoogleSignIn(host: HTMLElement, handler: (idToken: string | null) => void): GoogleSignIn {
  onCredential = handler;
  const render = async () => {
    const identity = await loadScript();
    host.replaceChildren();
    identity.renderButton(host, { type: "standard" });
  };
  let ready = render();
  ready.catch(() => undefined);
  return {
    async open() {
      await ready.catch(() => (ready = render()));
      const button = host.querySelector<HTMLElement>('[role="button"]');
      if (!button) throw new Error("google button is not ready");
      button.click();
    },
  };
}
