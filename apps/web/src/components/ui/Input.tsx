/**
 * 용도: 라벨·도움말·오류 메시지를 가진 한 줄 입력창.
 * 의존성: react>=18, tokens.css, Input.module.css
 * 사용 예:
 *     <Input label="이메일" type="email" helper="회사 메일을 입력하세요." />
 *     <Input label="이름" error="이름을 입력하세요." />
 * 출처: Figma "My Front Design" Components › Input (Default/Focus/Error/Disabled)
 * 재사용: code-snippet typescript/react/design-system에서 가져와 game_cat 테마(테두리 2px·단색 그림자·모서리 12)에 맞췄다.
 */
"use client";

import { type InputHTMLAttributes, useId } from "react";

import styles from "./Input.module.css";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  /** 화면에 보이는 라벨. 입력창과 연결된다. */
  label: string;
  /** 입력 도움말. 오류가 있으면 오류 메시지가 대신 보인다. */
  helper?: string;
  /** 오류 메시지. 값이 있으면 오류 상태가 된다. */
  error?: string;
}

export function Input({
  label,
  helper,
  error,
  id,
  disabled,
  className,
  ...rest
}: InputProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const messageId = `${inputId}-message`;
  const message = error || helper;

  const rootClass = [styles.root, disabled && styles.disabled, className]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={rootClass}>
      <label className={styles.label} htmlFor={inputId}>
        {label}
      </label>
      <input
        {...rest}
        id={inputId}
        disabled={disabled}
        className={[styles.field, error && styles.fieldError]
          .filter(Boolean)
          .join(" ")}
        aria-invalid={error ? true : undefined}
        aria-describedby={message ? messageId : undefined}
      />
      {message && (
        <p
          id={messageId}
          className={error ? styles.error : styles.helper}
        >
          {message}
        </p>
      )}
    </div>
  );
}
