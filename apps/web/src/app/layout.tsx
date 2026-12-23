import type { Metadata, Viewport } from "next";
import { Bagel_Fat_One, Noto_Sans_KR } from "next/font/google";
import { Suspense } from "react";

import { AppProvider } from "@/components/app/AppProvider";
import { AuthDialogs } from "@/components/auth/AuthDialogs";

import "./tokens.css";
import "./theme.css";
import "./globals.css";

// 글꼴: 제목 Bagel Fat One, 본문 Noto Sans KR(화면 명세 "시각 테마"). 빌드 때 받아 함께 배포한다.
const bagel = Bagel_Fat_One({ weight: "400", subsets: ["latin"], variable: "--font-bagel-fat-one", display: "swap" });
const noto = Noto_Sans_KR({ subsets: ["latin"], variable: "--font-noto-sans-kr", display: "swap" });

export const metadata: Metadata = {
  title: "game_cat",
  description: "직접 학습시킨 AI와 대결하는 웹 게임",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className={`${bagel.variable} ${noto.variable}`}>
      <body>
        {/* 가데이터 시나리오를 주소 쿼리에서 읽는다(useSearchParams). */}
        <Suspense>
          <AppProvider>
            {children}
            <AuthDialogs />
          </AppProvider>
        </Suspense>
      </body>
    </html>
  );
}
