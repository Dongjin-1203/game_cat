// 화면 공통 레이아웃 조각: 페이지 틀, 제목줄, 패널(shadcn/ui Card 모양), 보조 글자.
import type { ComponentProps, ReactNode } from "react";

import { Slot } from "radix-ui";

import { cardClassName } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export function Page({ children }: { children: ReactNode }) {
  return <div className="flex flex-col gap-6">{children}</div>;
}

/** 제목 + 설명(왼쪽)과 버튼 묶음(오른쪽). */
export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="m-0 font-display text-title-2 tracking-normal">{title}</h1>
        {subtitle && <p className="mt-1 mb-0 text-body-2 text-muted-foreground">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

/** 오른쪽 위 버튼과 그 아래 보조 글자. */
export function ActionColumn({ children }: { children: ReactNode }) {
  return <div className="flex flex-col items-end gap-1">{children}</div>;
}

export function SectionTitle({ className, ...props }: ComponentProps<"h2">) {
  return <h2 className={cn("m-0 font-display text-heading-2", className)} {...props} />;
}

/** 테두리 2px·4px 단색 그림자 패널. 안쪽 여백은 쓰는 곳에서 준다. */
export function Panel({ className, asChild = false, ...props }: ComponentProps<"div"> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "div";
  return <Comp data-slot="card" className={cn(cardClassName, "gap-0 py-0", className)} {...props} />;
}

export function Caption({ className, ...props }: ComponentProps<"span">) {
  return <span className={cn("text-caption-1 text-muted-foreground", className)} {...props} />;
}

/** 표 아래 보조 글자 + "더 보기" 줄. */
export function MoreRow({ children }: { children: ReactNode }) {
  return <div className="flex items-center justify-between px-4 py-3">{children}</div>;
}
