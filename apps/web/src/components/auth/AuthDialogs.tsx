"use client";

// L-01 구글 로그인 창과 L-02 닉네임 창. 어느 화면에서든 열린다(주소 쿼리 dialog=login|nickname).
import { usePathname, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { Modal } from "@/components/common/Modal";
import { PrivacyLink } from "@/components/common/PrivacyLink";
import { LoginPrivacyNotice, PRIVACY_PATH } from "@/components/common/PrivacyNotice";
import { TextField } from "@/components/common/TextField";
import { Button } from "@/components/ui/button";
import { ACCOUNT_PATH } from "@/lib/account-path";
import { useApiQuery } from "@/lib/use-api-query";

import { nicknameErrorMessage, normalizeNickname, validateNickname } from "./nickname";

export const LOGIN_EXPIRED_MESSAGE = "로그인이 만료됐어요. 다시 로그인해 주세요";
export const LOGIN_FAILED_MESSAGE = "로그인하지 못했어요. 다시 시도해 주세요";

function LoginDialog() {
  const { client, href, scenario, updateQuery } = useApp();
  const searchParams = useSearchParams();
  const open = scenario.dialog === "login";
  const expired = searchParams.get("reason") === "expired";
  const loadGuest = useCallback(() => client.getGuestSummary(), [client]);
  const guest = useApiQuery(loadGuest, open);
  const guestCount = guest.state.status === "success" ? guest.state.data.match_count : 0;
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const close = () => {
    setFailed(false);
    updateQuery({ dialog: null, reason: null });
  };

  const login = async () => {
    setBusy(true);
    setFailed(false);
    try {
      const { user } = await client.loginWithGoogle();
      if (guestCount > 0) {
        // 로그인 성공 직후에만 게스트 기록을 옮긴다. 실패해도 로그인은 유지하고 다음 로그인 때 다시 한다.
        await client.claimGuestMatches().catch(() => undefined);
      }
      updateQuery({
        as: user.nickname === null ? "new_member" : "member",
        dialog: user.nickname === null ? "nickname" : null,
        reason: null,
        state: scenario.state === "expired" ? null : scenario.state,
      });
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={close}
      hideClose
      title="로그인"
      description="로그인하면 전적과 리플레이가 저장되고 리더보드에 오릅니다"
      footer={
        <div className="flex w-full flex-col gap-2">
          <Button data-autofocus size="lg" onClick={login} loading={busy} className="w-full">
            구글로 계속하기
          </Button>
          <Button variant="outline" onClick={close} className="w-full">
            취소
          </Button>
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        {expired && (
          <p className="m-0 rounded-md bg-muted px-3 py-2 text-label-1 text-destructive" role="alert">
            {LOGIN_EXPIRED_MESSAGE}
          </p>
        )}
        {failed && (
          <p className="m-0 rounded-md bg-muted px-3 py-2 text-label-1 text-destructive" role="alert">
            {LOGIN_FAILED_MESSAGE}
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
      </div>
    </Modal>
  );
}

export function NicknameDialog() {
  const { client, scenario, updateQuery } = useApp();
  const pathname = usePathname();
  // 닉네임 전 회원은 창을 닫거나 새로 고쳐도 다음 접속 때 L-02를 다시 연다.
  // 처리방침(P-01)과 계정 화면(A-01)에서는 저절로 열지 않는다. 닫을 수 없는 창이라 본문을 읽거나 계정을 지울 수 없게 된다.
  const autoOpen =
    scenario.auth === "new_member" && scenario.dialog !== "login" && pathname !== PRIVACY_PATH && pathname !== ACCOUNT_PATH;
  const open = scenario.dialog === "nickname" || autoOpen;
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
      await client.setNickname(normalizeNickname(value));
      updateQuery({ as: "member", dialog: null, variant: null });
    } catch (err) {
      setError(nicknameErrorMessage(err) ?? "저장하지 못했어요. 다시 시도해 주세요");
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
