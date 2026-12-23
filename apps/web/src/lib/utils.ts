/** shadcn/ui 공통 도우미: 조건부 클래스를 합치고 Tailwind 충돌 클래스는 뒤의 것을 남긴다. */
import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// globals.css @theme의 글자 스타일(text-title-2 등)을 글자 크기로 알려 준다.
// 알리지 않으면 text-muted-foreground 같은 색 클래스와 충돌한다고 보고 한쪽을 지운다.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: [
        "display-3",
        "title-2",
        "title-3",
        "heading-1",
        "heading-2",
        "headline-1",
        "body-1",
        "body-2",
        "label-1",
        "label-2",
        "caption-1",
      ],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
