"use client";

/**
 * 용도: 라벨·도움말·오류 문구가 붙은 한 줄 입력(Figma Input: 라벨과 도움말 포함 높이 88). shadcn/ui Input과 Label로 만든다.
 * 사용 예: <TextField label="닉네임" helper="2~12자" error={error} value={v} onChange={...} />
 */
import { type ComponentProps, useId } from "react";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

export interface TextFieldProps extends ComponentProps<"input"> {
  label: string;
  /** 도움말. 오류가 있으면 오류 문구가 대신 보인다. */
  helper?: string;
  error?: string;
}

export function TextField({ label, helper, error, id, className, disabled, ...rest }: TextFieldProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const messageId = `${inputId}-message`;
  const message = error || helper;
  return (
    <div className={cn("flex flex-col items-start gap-1.5", disabled && "opacity-50", className)}>
      <Label htmlFor={inputId}>{label}</Label>
      <Input
        {...rest}
        id={inputId}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={message ? messageId : undefined}
      />
      {message && (
        <p id={messageId} className={cn("m-0 text-caption-1", error ? "text-destructive" : "text-muted-foreground")}>
          {message}
        </p>
      )}
    </div>
  );
}
