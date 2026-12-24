"use client";

// 계정 삭제 완료 안내. 계정 화면에서 홈으로 옮긴 뒤에 보여야 해서, 화면을 옮겨도 남는 공통 레이아웃에 둔다.
import { createContext, type ReactNode, useCallback, useContext, useState } from "react";

import { Modal } from "@/components/common/Modal";
import { Button } from "@/components/ui/button";

const ShowNoticeContext = createContext<() => void>(() => {});

export const useShowAccountDeleted = () => useContext(ShowNoticeContext);

export function AccountDeletedNotice({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const show = useCallback(() => setOpen(true), []);
  const close = () => setOpen(false);
  return (
    <ShowNoticeContext.Provider value={show}>
      {children}
      <Modal
        open={open}
        onClose={close}
        hideClose
        title="계정을 삭제했어요"
        description="회원 정보와 모든 기록을 지우고 로그아웃했습니다. 게스트로 계속 경기할 수 있어요"
        footer={
          <Button data-autofocus onClick={close}>
            확인
          </Button>
        }
      />
    </ShowNoticeContext.Provider>
  );
}
