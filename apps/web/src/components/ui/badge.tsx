import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

// Figma Components > Badge: height 20, radius full.
const badgeVariants = cva("inline-flex h-5 items-center rounded-full px-2 text-caption-1 font-medium whitespace-nowrap", {
  variants: {
    variant: {
      default: "bg-primary text-primary-foreground",
      secondary: "bg-secondary text-secondary-foreground",
      outline: "border border-border text-foreground",
      positive: "bg-positive-subtle text-positive",
      cautionary: "bg-cautionary-subtle text-cautionary",
      negative: "bg-negative-subtle text-negative",
    },
  },
  defaultVariants: { variant: "default" },
});

function Badge({ className, variant, ...props }: ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span data-slot="badge" className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
