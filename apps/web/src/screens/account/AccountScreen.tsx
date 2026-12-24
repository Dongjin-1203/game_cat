"use client";

// A-01 계정 관리: 닉네임 확인, 기록 삭제, 계정 삭제.
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { LoadError, LoadingBlock, Skeleton } from "@/components/common";
import { PlayerCatArt } from "@/components/common/CatArt";
import { Modal } from "@/components/common/Modal";
import { Button } from "@/components/ui/button";
import type { User } from "@/lib/api/types";
import { persistentQuery, withQuery } from "@/lib/mock/scenario";
import { useApiQuery } from "@/lib/use-api-query";

import { Page, PageHeader, Panel, SectionTitle } from "../layout";
import { useShowAccountDeleted } from "./AccountDeletedNotice";
import { DELETION_COPY, type DeletionKind } from "./deletion";
import { DeletionDialog } from "./DeletionDialog";

function GuestAccount() {
  const { openLogin } = useApp();
  return (
    <Panel className="items-center gap-3 px-6 py-10 text-center">
      <PlayerCatArt size={120} alt="" />
      <p className="m-0 font-display text-heading-2">로그인하면 계정을 관리할 수 있어요</p>
      <Button onClick={() => openLogin()}>구글로 로그인</Button>
    </Panel>
  );
}

function DeletionPanel({ kind, onOpen }: { kind: DeletionKind; onOpen: (kind: DeletionKind, button: HTMLElement) => void }) {
  const { action, summary } = DELETION_COPY[kind];
  return (
    <Panel asChild className="flex-row flex-wrap items-center justify-between gap-4 p-6">
      <section aria-label={action}>
        <div className="min-w-0">
          <SectionTitle>{action}</SectionTitle>
          <p className="mt-1 mb-0 text-body-2 text-muted-foreground">{summary}</p>
        </div>
        <Button variant={kind === "account" ? "destructive" : "outline"} onClick={(event) => onOpen(kind, event.currentTarget)}>
          {action}
        </Button>
      </section>
    </Panel>
  );
}

function MemberAccount({ user }: { user: User }) {
  const { scenario } = useApp();
  const router = useRouter();
  const showAccountDeleted = useShowAccountDeleted();
  const [confirming, setConfirming] = useState<DeletionKind | null>(null);
  const [recordsDeleted, setRecordsDeleted] = useState(false);
  const opener = useRef<HTMLElement>(null);
  const open = (kind: DeletionKind, button: HTMLElement) => {
    opener.current = button;
    setConfirming(kind);
  };
  const closeNotice = () => setRecordsDeleted(false);

  const deleted = () => {
    setConfirming(null);
    if (confirming === "records") {
      setRecordsDeleted(true);
      return;
    }
    // 세션 쿠키는 서버가 지웠다. 화면도 게스트로 바꾸고, 뒤로 가기로 계정 화면에 돌아오지 않게 주소를 바꿔 넣는다.
    showAccountDeleted();
    router.replace(withQuery("/", persistentQuery({ ...scenario, auth: "guest" })));
  };

  return (
    <>
      <Panel className="gap-1 p-6">
        <span className="text-label-1 text-muted-foreground">닉네임</span>
        <strong className="text-headline-1">{user.nickname ?? "닉네임 정하기 전"}</strong>
      </Panel>
      <DeletionPanel kind="records" onOpen={open} />
      <DeletionPanel kind="account" onOpen={open} />
      {confirming && (
        <DeletionDialog
          kind={confirming}
          userId={user.user_id}
          returnFocusRef={opener}
          onClose={() => setConfirming(null)}
          onDeleted={deleted}
        />
      )}
      <Modal
        open={recordsDeleted}
        onClose={closeNotice}
        hideClose
        returnFocusRef={opener}
        title="기록을 삭제했어요"
        description="계정과 닉네임은 그대로입니다. 새 경기부터 전적이 다시 쌓여요"
        footer={
          <Button data-autofocus onClick={closeNotice}>
            확인
          </Button>
        }
      />
    </>
  );
}

function LoadMember() {
  const { client, handleAuthError } = useApp();
  const loadMe = useCallback(() => client.getMe(), [client]);
  const me = useApiQuery(loadMe);
  useEffect(() => {
    if (me.state.status === "error") handleAuthError(me.state.error);
  }, [handleAuthError, me.state]);

  if (me.state.status === "success") return <MemberAccount user={me.state.data} />;
  if (me.state.status === "error") return <LoadError onRetry={me.retry} />;
  return (
    <LoadingBlock>
      <div className="flex flex-col gap-6">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} height={100} />
        ))}
      </div>
    </LoadingBlock>
  );
}

export function AccountScreen() {
  const { isMember } = useApp();
  return (
    <Page>
      <PageHeader title="계정 관리" />
      {isMember ? <LoadMember /> : <GuestAccount />}
    </Page>
  );
}
