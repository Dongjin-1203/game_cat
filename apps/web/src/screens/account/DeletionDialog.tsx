"use client";

// 기록 삭제·계정 삭제 확인 창. 지워지는 것과 남는 것을 보여 주고, 실패하면 창 안에 알린다.
import { type RefObject, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { Modal } from "@/components/common/Modal";
import { PrivacyLink } from "@/components/common/PrivacyLink";
import { Button } from "@/components/ui/button";

import { DELETION_COPY, type DeletionKind, deletionFailureMessage, TRAINING_COPY_NOTE } from "./deletion";

function ItemList({ title, items }: { title: string; items: string[] }) {
  return (
    <section>
      <h3 className="m-0 font-sans text-label-1 font-bold">{title}</h3>
      <ul className="mt-1 mb-0 list-disc pl-5 text-label-1 font-normal">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

/** 확인 창의 본문. */
export function DeletionDetails({ kind, error }: { kind: DeletionKind; error: string | null }) {
  const { removed, kept } = DELETION_COPY[kind];
  return (
    <div className="flex flex-col gap-3">
      {/* 낮은 화면에서도 아래 단추가 보이게 목록만 스크롤한다 */}
      <div className="flex max-h-[50dvh] flex-col gap-3 overflow-y-auto">
        <ItemList title="지워지는 것" items={removed} />
        <ItemList title="남는 것" items={kept} />
        <p className="m-0 text-label-1 font-normal">{TRAINING_COPY_NOTE}</p>
      </div>
      {error && (
        <p className="m-0 rounded-md bg-muted px-3 py-2 text-label-1 text-destructive" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function DeletionDialog({
  kind,
  userId,
  returnFocusRef,
  onClose,
  onDeleted,
}: {
  kind: DeletionKind;
  /** 창을 열 때의 회원. 그 사이 다른 탭에서 계정이 바뀌었으면 지우지 않는다. */
  userId: string;
  returnFocusRef: RefObject<HTMLElement | null>;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const { session } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { action, title } = DELETION_COPY[kind];

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await (kind === "records" ? session.deleteRecords(userId) : session.deleteAccount(userId));
      onDeleted();
    } catch (cause) {
      setBusy(false);
      // 로그인이 만료됐으면 이 창을 닫고 로그인 창에 넘긴다.
      if (session.handleAuthError(cause)) onClose();
      else setError(deletionFailureMessage(cause));
    }
  };

  return (
    <Modal
      open
      // 지우는 중에는 닫을 수 없다(닫아도 취소되지 않는다).
      onClose={busy ? undefined : onClose}
      hideClose
      returnFocusRef={returnFocusRef}
      title={title}
      description="삭제하면 되돌릴 수 없습니다"
      footer={
        <>
          {/* 실수로 Enter를 눌러 지우지 않게 취소에 먼저 초점을 둔다 */}
          <Button data-autofocus variant="outline" onClick={onClose} aria-disabled={busy || undefined}>
            취소
          </Button>
          <Button variant="destructive" onClick={submit} loading={busy}>
            {action}
          </Button>
        </>
      }
    >
      <div className="flex flex-col items-start gap-3">
        <DeletionDetails kind={kind} error={error} />
        <PrivacyLink newTab />
      </div>
    </Modal>
  );
}
