/**
 * 용도: 확인·취소·닫기 버튼이 있는 모달 대화상자. 네이티브 <dialog>를 써서
 *       열면 포커스가 안으로 들어가고, Tab은 모달 안에서만 돌며, Esc로 닫히고,
 *       닫으면 연 요소로 포커스가 돌아간다.
 * 의존성: react>=18, tokens.css, Modal.module.css, Button.tsx
 * 사용 예:
 *     <Modal open={open} onClose={() => setOpen(false)} title="로그인"
 *            footer={<Button data-autofocus onClick={login}>구글로 계속하기</Button>}>
 *       본문
 *     </Modal>
 * 변경: 확인·취소 버튼 대신 footer 슬롯, 닫을 수 없는 창(onClose 없음), 주 버튼 첫 포커스를 더했다.
 * 출처: Figma에 모달 컴포넌트 없음. Card 구조와 popover·Elevation/Large 토큰으로 구성.
 * 재사용: code-snippet typescript/react/design-system에서 가져와 game_cat 테마(테두리 2px·단색 그림자·모서리 12)에 맞췄다.
 */
"use client";

import {
  type KeyboardEvent,
  type ReactNode,
  useEffect,
  useId,
  useRef,
} from "react";

import styles from "./Modal.module.css";

export interface ModalProps {
  open: boolean;
  /**
   * 취소·닫기·Esc·배경 클릭 때 호출된다. 부모가 open을 false로 바꾼다.
   * 없으면 닫을 수 없는 창이다(닫기 버튼 없음, Esc·배경 클릭 무시). 예: L-02 닉네임.
   */
  onClose?: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  /** 하단 버튼 영역. 주 버튼에 `data-autofocus`를 달면 열릴 때 그 버튼에 포커스가 간다. */
  footer?: ReactNode;
  /** 오른쪽 위 닫기(×) 버튼을 숨긴다. */
  hideClose?: boolean;
  /** 제목 정렬. 결과 카드처럼 가운데 정렬이 필요할 때 쓴다. */
  align?: "start" | "center";
}

const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Tab·Shift+Tab이 첫/마지막 요소에서 반대쪽 끝으로 돌게 한다. */
function trapTab(event: KeyboardEvent<HTMLDialogElement>): void {
  if (event.key !== "Tab") return;
  const items = Array.from(
    event.currentTarget.querySelectorAll<HTMLElement>(FOCUSABLE),
  );
  if (items.length === 0) return;
  const first = items[0];
  const last = items[items.length - 1];
  const active = document.activeElement as HTMLElement | null;
  // 포커스가 목록 밖(dialog 자신, 비활성화된 버튼, body)에 있어도 모달 안으로 되돌린다
  const inList = active !== null && items.includes(active);
  if (event.shiftKey && (!inList || active === first)) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (!inList || active === last)) {
    event.preventDefault();
    first.focus();
  }
}

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  hideClose = false,
  align = "start",
}: ModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      returnFocusRef.current = document.activeElement as HTMLElement | null;
      dialog.showModal();
      // 열릴 때 주 버튼에 포커스(README 공통 상태: 접근성)
      dialog.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
      returnFocusRef.current?.focus();
    }
  }, [open]);

  useEffect(() => {
    const dialog = dialogRef.current;
    return () => {
      if (dialog?.open) dialog.close();
    };
  }, []);

  return (
    <dialog
      ref={dialogRef}
      className={styles.dialog}
      aria-labelledby={titleId}
      aria-describedby={description ? descriptionId : undefined}
      // Esc: 브라우저가 직접 닫지 않게 막고 부모 상태로 닫는다
      onCancel={(event) => {
        event.preventDefault();
        onClose?.();
      }}
      // 포커스 가둠: 브라우저 주소창 등으로 빠져나가지 않게 한다
      onKeyDown={trapTab}
      // 배경(::backdrop) 클릭은 dialog 자신이 target이 된다
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose?.();
      }}
    >
      <div className={[styles.panel, align === "center" && styles.center].filter(Boolean).join(" ")}>
        <header className={styles.header}>
          <h2 id={titleId} className={styles.title}>
            {title}
          </h2>
          {onClose && !hideClose && (
            <button
              type="button"
              className={styles.close}
              onClick={onClose}
              aria-label="닫기"
            >
              <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                <path
                  d="M4 4l8 8M12 4l-8 8"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                />
              </svg>
            </button>
          )}
        </header>
        {description && (
          <p id={descriptionId} className={styles.description}>
            {description}
          </p>
        )}
        {children && <div className={styles.body}>{children}</div>}
        {footer && <footer className={styles.footer}>{footer}</footer>}
      </div>
    </dialog>
  );
}
