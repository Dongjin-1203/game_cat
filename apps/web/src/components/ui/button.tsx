/**
 * 용도: shadcn/ui Button. 종류·크기·비활성·로딩 상태.
 * 출처: shadcn/ui (new-york) button. Figma Components › Button (Primary, Secondary, Outline, Ghost, Destructive × sm 32, md 40, lg 48).
 * 변경: game_cat 테마 B(테두리 2px·단색 그림자·누르면 그림자 없이 2px 이동), loading 상태를 더했다.
 *     loading이나 aria-disabled면 클릭을 막되 disabled 대신 aria-disabled를 써서 포커스가 버튼에 남는다(모달 안 포커스 유지).
 * 사용 예:
 *     <Button onClick={save}>저장</Button>
 *     <Button variant="outline" size="sm" loading>불러오는 중</Button>
 *     <Button asChild variant="outline"><Link href="/records">전적</Link></Button>
 */
"use client";

import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import * as React from "react";

import { cn } from "@/lib/utils";

const noopSubscribe = () => () => {};

const buttonVariants = cva(
  "inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-lg border-2 border-border whitespace-nowrap shadow-sm transition-[transform,box-shadow] outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring active:not-aria-disabled:not-disabled:translate-x-0.5 active:not-aria-disabled:not-disabled:translate-y-0.5 active:not-aria-disabled:not-disabled:shadow-none disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground",
        secondary: "bg-accent text-secondary-foreground",
        outline: "bg-card text-foreground",
        ghost: "border-transparent bg-transparent text-foreground shadow-none",
        destructive: "bg-destructive text-destructive-foreground",
        link: "border-transparent bg-transparent text-foreground underline underline-offset-4 shadow-none",
      },
      size: {
        sm: "h-8 gap-1 rounded-sm px-3 text-label-2",
        default: "h-10 px-4 text-label-1",
        lg: "h-12 gap-2 px-5 text-body-1",
        icon: "size-8 rounded-sm",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

type ButtonProps = React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean;
    /** 처리 중 표시. 클릭은 막고 aria-busy를 켠다. */
    loading?: boolean;
  };

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  loading = false,
  disabled,
  type = "button",
  children,
  onClick,
  "aria-disabled": ariaDisabled,
  ...props
}: ButtonProps) {
  const mergedAriaDisabled = loading ? true : ariaDisabled;
  const blocked = mergedAriaDisabled === true || mergedAriaDisabled === "true";

  // 막힌 상태에서는 버튼 자신에 네이티브 리스너를 달아 위임된 리스너까지 클릭이 올라가지 않게 한다.
  const ref = React.useRef<HTMLButtonElement>(null);
  // JavaScript가 붙기 전(서버 HTML)에는 막힌 버튼을 진짜 disabled로 그려 폼 제출을 막는다.
  const hydrated = React.useSyncExternalStore(noopSubscribe, () => true, () => false);
  React.useEffect(() => {
    const el = ref.current;
    if (!el || !blocked) return;
    const stop = (event: Event) => {
      event.preventDefault();
      event.stopPropagation();
    };
    el.addEventListener("click", stop);
    return () => el.removeEventListener("click", stop);
  }, [blocked]);

  const handleClick = (event: React.MouseEvent<HTMLButtonElement>) => {
    if (blocked) {
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    onClick?.(event);
  };

  const classes = cn(buttonVariants({ variant, size, className }));

  if (asChild) {
    return (
      <Slot.Root data-slot="button" className={classes} {...props}>
        {children}
      </Slot.Root>
    );
  }

  return (
    <button
      data-slot="button"
      {...props}
      ref={ref}
      type={type}
      className={classes}
      disabled={disabled || (blocked && !hydrated)}
      aria-disabled={mergedAriaDisabled}
      aria-busy={loading || undefined}
      onClick={handleClick}
    >
      {loading && (
        <span
          className="size-[1em] animate-spin rounded-full border-2 border-current border-r-transparent motion-reduce:[animation-duration:2.4s]"
          aria-hidden="true"
        />
      )}
      {children}
    </button>
  );
}

export { Button, buttonVariants };
