/**
 * 용도: shadcn/ui Badge.
 * 변경: 높이 20·radius full(design.md 5-1), game_cat 배지 색(난이도·결과·AI·나·게스트, docs/screens/README.md "시각 테마")을 variant로 더했다.
 * 사용 예: <Badge variant="hard">어려움</Badge>
 */
import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import * as React from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex h-5 w-fit shrink-0 items-center justify-center gap-1 overflow-hidden rounded-full border border-transparent px-2 text-caption-1 font-bold whitespace-nowrap [&>svg]:pointer-events-none [&>svg]:size-3",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground",
        secondary: "bg-secondary text-secondary-foreground",
        destructive: "bg-destructive text-destructive-foreground",
        outline: "border-border bg-card text-foreground",
        // 난이도: 쉬움·보통·어려움·최강
        easy: "bg-difficulty-easy text-difficulty-easy-foreground",
        normal: "bg-difficulty-normal text-difficulty-normal-foreground",
        hard: "bg-difficulty-hard text-difficulty-hard-foreground",
        champion: "bg-difficulty-champion text-difficulty-champion-foreground",
        // AI 배지는 하늘색, 알고리즘·게스트는 연분홍
        ai: "bg-secondary text-foreground",
        muted: "bg-muted text-foreground",
        // 결과: 승 라임, 패 연분홍, 포기 흰 바탕에 흐린 글자
        win: "bg-accent text-foreground",
        loss: "bg-muted text-foreground",
        forfeit: "border-border bg-card text-muted-foreground",
        me: "bg-accent text-foreground",
        // 진한 바탕 태그(리플레이)
        inverse: "bg-foreground text-card",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

function Badge({
  className,
  variant = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span";

  return <Comp data-slot="badge" data-variant={variant} className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
