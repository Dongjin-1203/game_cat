/**
 * 용도: 종류·크기·비활성·로딩 상태를 가진 버튼.
 * 의존성: react>=18, tokens.css, Button.module.css
 * 사용 예:
 *     <Button variant="primary" size="md" onClick={save}>저장</Button>
 *     <Button variant="outline" loading>불러오는 중</Button>
 * 출처: Figma "My Front Design" Components › Button (Variant × Size × State)
 * 재사용: code-snippet typescript/react/design-system에서 가져와 game_cat 테마(테두리 2px·단색 그림자·모서리 12)에 맞췄다.
 *       (로딩 상태는 Figma에 없음)
 */
"use client";

import {
  type ButtonHTMLAttributes,
  type MouseEvent,
  useEffect,
  useRef,
  useSyncExternalStore,
} from "react";

const noopSubscribe = () => () => {};

import styles from "./Button.module.css";

export type ButtonVariant =
  | "primary"
  | "secondary"
  | "outline"
  | "ghost"
  | "destructive";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /**
   * 처리 중 표시. 클릭은 막지만 disabled 대신 aria-disabled를 써서
   * 포커스가 버튼에 남는다(모달 안 포커스 유지). aria-busy도 켠다.
   * 호출자가 aria-disabled를 직접 줘도 같은 방식으로 클릭을 막는다.
   */
  loading?: boolean;
}

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  disabled,
  type = "button",
  className,
  children,
  onClick,
  "aria-disabled": ariaDisabled,
  ...rest
}: ButtonProps) {
  const classes = [styles.button, styles[variant], styles[size], className]
    .filter(Boolean)
    .join(" ");
  // 로딩이면 켜고, 아니면 호출자 값을 그대로 둔다
  const mergedAriaDisabled = loading ? true : ariaDisabled;
  const blocked = mergedAriaDisabled === true || mergedAriaDisabled === "true";

  // 막힌 상태에서는 버튼 자신에 네이티브 리스너를 달아 클릭이 위로 올라가지 않게 한다.
  // (React 루트나 document에 위임된 네이티브 리스너까지 막기 위해 대상 단계에서 멈춘다)
  const buttonRef = useRef<HTMLButtonElement>(null);
  // JavaScript가 붙기 전(서버 HTML)에는 막힌 버튼을 진짜 disabled로 그려 폼 제출을 막는다.
  // hydration 뒤에는 aria-disabled로 바꿔 포커스가 버튼에 남게 한다.
  // (서버 렌더는 false, 브라우저는 true. effect 안 setState 대신 useSyncExternalStore로 판정한다)
  const hydrated = useSyncExternalStore(noopSubscribe, () => true, () => false);
  useEffect(() => {
    const el = buttonRef.current;
    if (!el || !blocked) return;
    const stop = (event: Event) => {
      event.preventDefault();
      event.stopPropagation();
    };
    el.addEventListener("click", stop);
    return () => el.removeEventListener("click", stop);
  }, [blocked]);

  const handleClick = (event: MouseEvent<HTMLButtonElement>) => {
    if (blocked) {
      // 폼 제출과 상위 요소의 클릭 핸들러(이벤트 위임 포함)까지 막는다
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    onClick?.(event);
  };

  return (
    <button
      {...rest}
      ref={buttonRef}
      type={type}
      className={classes}
      disabled={disabled || (blocked && !hydrated)}
      aria-disabled={mergedAriaDisabled}
      aria-busy={loading || undefined}
      onClick={handleClick}
    >
      {loading && <span className={styles.spinner} aria-hidden="true" />}
      {children}
    </button>
  );
}
