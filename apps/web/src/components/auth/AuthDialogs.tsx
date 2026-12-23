"use client";

// L-01 구글 로그인 창과 L-02 닉네임 창. 어느 화면에서든 열린다(주소 쿼리 dialog=login|nickname).
import { useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Modal } from "@/components/ui/Modal";
import { useApiQuery } from "@/lib/use-api-query";

import styles from "./AuthDialogs.module.css";
import { nicknameErrorMessage, normalizeNickname, validateNickname } from "./nickname";

export const LOGIN_EXPIRED_MESSAGE = "로그인이 만료됐어요. 다시 로그인해 주세요";
export const LOGIN_FAILED_MESSAGE = "로그인하지 못했어요. 다시 시도해 주세요";

function LoginDialog() {
  const { client, scenario, updateQuery } = useApp();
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
        <div className={styles.stack}>
          <Button data-autofocus size="lg" onClick={login} loading={busy} className={styles.full}>
            구글로 계속하기
          </Button>
          <Button variant="outline" onClick={close} className={styles.full}>
            취소
          </Button>
        </div>
      }
    >
      <div className={styles.body}>
        {expired && (
          <p className={styles.alert} role="alert">
            {LOGIN_EXPIRED_MESSAGE}
          </p>
        )}
        {failed && (
          <p className={styles.alert} role="alert">
            {LOGIN_FAILED_MESSAGE}
          </p>
        )}
        {guestCount > 0 && (
          <div className={styles.migrate}>
            <strong>이 브라우저의 게스트 경기 {guestCount}판을 계정으로 옮깁니다</strong>
            <span>옮긴 경기도 전적에 보이고, Elo는 옮긴 뒤 다시 계산합니다</span>
          </div>
        )}
        <p className={styles.fine}>계속하면 이용약관과 개인정보 처리방침에 동의하게 됩니다</p>
        <p className={styles.fine}>경기 리플레이는 이름 없이 AI 학습에 쓰이고 1년 보관됩니다</p>
      </div>
    </Modal>
  );
}

function NicknameDialog() {
  const { client, scenario, updateQuery } = useApp();
  // 닉네임 전 회원은 창을 닫거나 새로 고쳐도 다음 접속 때 L-02를 다시 연다.
  const open = scenario.dialog === "nickname" || (scenario.auth === "new_member" && scenario.dialog !== "login");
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
      <form className={styles.form} onSubmit={submit} noValidate>
        <Input
          label="닉네임"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          helper="2~12자, 한글·영문·숫자만. 정한 뒤에는 바꿀 수 없어요(MVP)"
          error={error ?? undefined}
          autoComplete="off"
          maxLength={64}
          className={styles.full}
        />
        <Button data-autofocus type="submit" size="lg" loading={busy} className={styles.full}>
          시작하기
        </Button>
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
