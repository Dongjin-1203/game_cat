// 상단 간판 탭 아이콘(발바닥, 배구공, 트로피). 팀 Figma에서 새로 그린 벡터이고, 지금 화면 표시에 따라 글자색을 따라간다.
import type { ReactNode } from "react";

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg viewBox="0 0 28 28" fill="none" aria-hidden="true" className="size-7 shrink-0 max-md:size-6">
      {children}
    </svg>
  );
}

export function PawIcon() {
  return (
    <Icon>
      <g fill="currentColor">
        <path d="M14 13.5C18.6 13.5 22.3 17.4 22.3 21C22.3 24.2 18.9 25.2 14 25.2C9.1 25.2 5.7 24.2 5.7 21C5.7 17.4 9.4 13.5 14 13.5Z" />
        <ellipse cx="4.9" cy="12.6" rx="2.4" ry="3.1" />
        <ellipse cx="10.4" cy="6.6" rx="2.6" ry="3.6" />
        <ellipse cx="17.6" cy="6.6" rx="2.6" ry="3.6" />
        <ellipse cx="23.1" cy="12.6" rx="2.4" ry="3.1" />
      </g>
    </Icon>
  );
}

export function VolleyballIcon() {
  return (
    <Icon>
      <g stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
        <circle cx="14" cy="14" r="11" />
        <path d="M14 14C16.75 10.15 16.2 6.3 14 3M14 14C15.96 18.31 19.57 19.76 23.53 19.5M14 14C9.29 13.54 6.23 15.94 4.47 19.5M15.87 9.05C18.95 8.5 21.92 9.05 24.23 10.04M17.35 18.09C16.29 21.04 14.33 23.33 12.31 24.84M8.78 14.86C6.76 12.46 5.75 9.62 5.46 7.12" />
      </g>
    </Icon>
  );
}

export function TrophyIcon() {
  return (
    <Icon>
      <g stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
        <path d="M7 3L11.5 6.5H16.5L21 3V11.5C21 15.6 18 18 14 18C10 18 7 15.6 7 11.5V3Z" />
        <path d="M7 8H3.4C3.4 11.6 4.8 13.4 7.6 13.8M21 8H24.6C24.6 11.6 23.2 13.4 20.4 13.8M14 18V21.5M14 21.5C10.5 21.5 8.5 22.6 8.5 24.8H19.5C19.5 22.6 17.5 21.5 14 21.5Z" />
      </g>
    </Icon>
  );
}
