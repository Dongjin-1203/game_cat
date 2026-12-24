"use client";

/**
 * 용도: 화면에서 쓰는 모달. shadcn/ui Dialog(Radix)를 감싸 화면 명세의 규칙을 한곳에 둔다.
 *   - onClose가 없으면 닫을 수 없는 창이다(닫기 버튼 없음, Esc·배경 클릭 무시). 예: L-02 닉네임, R-01 결과.
 *   - footer 안 주 버튼에 `data-autofocus`를 달면 열릴 때 그 버튼에 포커스가 간다(README 공통 상태: 접근성).
 * 사용 예:
 *     <Modal open={open} onClose={() => setOpen(false)} title="로그인"
 *            footer={<Button data-autofocus onClick={login}>구글로 계속하기</Button>}>
 *       본문
 *     </Modal>
 */
import { type ReactNode, type RefObject, useRef } from "react";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

export interface ModalProps {
  open: boolean;
  /** 취소·닫기·Esc·배경 클릭 때 호출된다. 없으면 닫을 수 없는 창이다. */
  onClose?: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  /** 오른쪽 위 닫기(×) 버튼을 숨긴다. */
  hideClose?: boolean;
  /** 제목·버튼 정렬. 결과 카드처럼 가운데 정렬이 필요할 때 쓴다. */
  align?: "start" | "center";
  /** 닫힌 뒤 초점을 돌려줄 요소(보통 창을 연 단추). */
  returnFocusRef?: RefObject<HTMLElement | null>;
}

export function Modal({ open, onClose, title, description, children, footer, hideClose = false, align = "start", returnFocusRef }: ModalProps) {
  const center = align === "center";
  const contentRef = useRef<HTMLDivElement>(null);
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose?.()}>
      <DialogContent
        ref={contentRef}
        showCloseButton={Boolean(onClose) && !hideClose}
        // 설명이 없으면 aria-describedby를 비워 Radix 경고를 끈다
        {...(description ? {} : { "aria-describedby": undefined })}
        onOpenAutoFocus={(event) => {
          const target = contentRef.current?.querySelector<HTMLElement>("[data-autofocus]");
          if (target) {
            event.preventDefault();
            target.focus();
          }
        }}
        onCloseAutoFocus={(event) => {
          if (!returnFocusRef?.current) return;
          event.preventDefault();
          returnFocusRef.current.focus();
        }}
        onEscapeKeyDown={(event) => !onClose && event.preventDefault()}
        onInteractOutside={(event) => !onClose && event.preventDefault()}
        className={cn(center && "text-center")}
      >
        <DialogHeader className={cn(center ? "items-center text-center sm:text-center" : "text-left")}>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        {children && <div className="text-body-2">{children}</div>}
        {footer && (
          <DialogFooter className={cn("flex-row flex-wrap gap-2", center ? "justify-center sm:justify-center" : "justify-end")}>
            {footer}
          </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
}
