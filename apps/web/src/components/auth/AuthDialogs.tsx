"use client";

// L-01 구글 로그인 창과 L-02 닉네임 창. 어느 화면에서든 열린다(여는 조건은 lib/session.ts의 login·user).
import { usePathname } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { Modal } from "@/components/common/Modal";
import { PrivacyLink } from "@/components/common/PrivacyLink";
import { LoginPrivacyNotice, PRIVACY_PATH } from "@/components/common/PrivacyNotice";
import { TextField } from "@/components/common/TextField";
import { Button } from "@/components/ui/button";
import { ACCOUNT_PATH } from "@/lib/account-path";
import { failureMessage, guestResultsLostMessage } from "@/lib/api/failure";
import { MOCK_MODE } from "@/lib/api/mode";
import { isApiError } from "@/lib/api/types";
import { type GoogleSignIn, prepareGoogleSignIn } from "@/lib/google-identity";
import { useApiQuery } from "@/lib/use-api-query";

import { nicknameErrorMessage, normalizeNickname, validateNickname } from "./nickname";

export const LOGIN_EXPIRED_MESSAGE = "로그인이 만료됐어요. 다시 로그인해 주세요";
export const LOGIN_FAILED_MESSAGE = "로그인하지 못했어요. 다시 시도해 주세요";
export const MIGRATION_EXPIRED_MESSAGE = "게스트 기록을 옮기지 못했어요. 다음에 로그인할 때 다시 옮길게요";

/** 구글이 만든 단추를 두는 자리. 보이지 않고 초점도 받지 않는다. 우리 단추가 대신 누른다. */
function GoogleButtonHost({ onReady, onToken }: { onReady: (google: GoogleSignIn) => void; onToken: (idToken: string | null) => void }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (host.current) onReady(prepareGoogleSignIn(host.current, onToken));
  }, [onReady, onToken]);
  return <div ref={host} inert aria-hidden="true" className="pointer-events-none absolute size-px overflow-hidden opacity-0" />;
}

function LoginDialog() {
  const { client, href, session, login: dialog } = useApp();
  const open = dialog !== null;
  const loadGuest = useCallback(() => client.getGuestSummary(), [client]);
  const guest = useApiQuery(loadGuest, open);
  const guestCount = guest.state.status === "success" ? guest.state.data.match_count : 0;
  const google = useRef<GoogleSignIn | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** 로그인은 됐지만 게스트 기록에 대해 알릴 것이 있으면 창을 닫지 않고 이 문구를 보인다. */
  const [notice, setNotice] = useState<string | null>(null);

  const close = () => {
    setError(null);
    setNotice(null);
    session.closeLogin();
  };

  const login = useCallback(
    async (idToken: string | null) => {
      setBusy(true);
      setError(null);
      try {
        if (idToken === null) throw new Error("no credential");
        const { migrationExpired, lostGuestResults } = await session.login(idToken);
        if (migrationExpired) setNotice(MIGRATION_EXPIRED_MESSAGE);
        else if (lostGuestResults > 0) setNotice(guestResultsLostMessage(lostGuestResults));
      } catch (cause) {
        setError(failureMessage(cause, LOGIN_FAILED_MESSAGE));
      } finally {
        setBusy(false);
      }
    },
    [session],
  );
  const setGoogle = useCallback((ready: GoogleSignIn) => {
    google.current = ready;
  }, []);

  const start = async () => {
    if (MOCK_MODE) return login("mock");
    setError(null);
    try {
      // 구글 창을 그냥 닫으면 구글이 알려 주지 않는다. 그래서 토큰을 받은 뒤에만 단추를 처리 중으로 바꾼다.
      if (!google.current) throw new Error("google sign-in is not ready");
      await google.current.open();
    } catch {
      setError(LOGIN_FAILED_MESSAGE);
    }
  };

  if (notice) {
    return (
      <Modal
        open={open}
        onClose={close}
        hideClose
        title="로그인"
        description={notice}
        footer={
          <Button data-autofocus size="lg" onClick={close} className="w-full">
            확인
          </Button>
        }
      />
    );
  }

  return (
    <Modal
      open={open}
      onClose={close}
      hideClose
      title="로그인"
      description="로그인하면 전적과 리플레이가 저장되고 리더보드에 오릅니다"
      footer={
        <div className="flex w-full flex-col gap-2">
          <Button data-autofocus size="lg" onClick={start} loading={busy} className="w-full">
            구글로 계속하기
          </Button>
          <Button variant="outline" onClick={close} className="w-full">
            취소
          </Button>
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        {dialog?.expired && (
          <p className="m-0 rounded-md bg-muted px-3 py-2 text-label-1 text-destructive" role="alert">
            {LOGIN_EXPIRED_MESSAGE}
          </p>
        )}
        {error && (
          <p className="m-0 rounded-md bg-muted px-3 py-2 text-label-1 text-destructive" role="alert">
            {error}
          </p>
        )}
        {guestCount > 0 && (
          <div className="flex flex-col gap-1 rounded-md bg-muted p-3 text-caption-1">
            <strong className="text-label-1 font-bold">이 브라우저의 게스트 경기 {guestCount}판을 계정으로 옮깁니다</strong>
            <span>옮긴 경기도 전적에 보이고, Elo는 옮긴 뒤 다시 계산합니다</span>
          </div>
        )}
        <p className="m-0 text-caption-1 text-muted-foreground">
          <LoginPrivacyNotice href={href(PRIVACY_PATH)} />
        </p>
        {!MOCK_MODE && <GoogleButtonHost onReady={setGoogle} onToken={login} />}
      </div>
    </Modal>
  );
}

export function NicknameDialog() {
  const { client, session, user, login } = useApp();
  const pathname = usePathname();
  // 닉네임 전 회원은 창을 닫거나 새로 고쳐도 다음 접속 때 L-02를 다시 연다.
  // 처리방침(P-01)과 계정 화면(A-01)에서는 저절로 열지 않는다. 닫을 수 없는 창이라 본문을 읽거나 계정을 지울 수 없게 된다.
  const open =
    user !== null && user.nickname === null && login === null && pathname !== PRIVACY_PATH && pathname !== ACCOUNT_PATH;
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const formatError = validateNickname(value);
    if (formatError) {
      setError(formatError);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      session.setUser(await client.setNickname(normalizeNickname(value)));
    } catch (err) {
      // 다른 탭에서 이미 정했으면 그 닉네임을 다시 읽어 창을 닫는다.
      if (isApiError(err, "NICKNAME_ALREADY_SET")) void session.check();
      else if (!session.handleAuthError(err)) {
        setError(nicknameErrorMessage(err) ?? failureMessage(err, "저장하지 못했어요. 다시 시도해 주세요"));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title="닉네임 정하기" description="리더보드에는 구글 이름 대신 이 닉네임이 보입니다">
      <form className="flex flex-col gap-4" onSubmit={submit} noValidate>
        <TextField
          label="닉네임"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          helper="2~12자, 한글·영문·숫자만. 정한 뒤에는 바꿀 수 없어요(MVP)"
          error={error ?? undefined}
          autoComplete="off"
          maxLength={64}
          className="w-full"
        />
        <Button data-autofocus type="submit" size="lg" loading={busy} className="w-full">
          시작하기
        </Button>
        {/* 입력하던 닉네임을 잃지 않게 새 탭으로 연다 */}
        <PrivacyLink newTab className="self-center" />
      </form>
    </Modal>
  );
}

export function AuthDialogs() {
  return (
    <>
      <LoginDialog />
      <NicknameDialog />
    </>
  );
}
