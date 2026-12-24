import type { Metadata } from "next";

import { PrivacyScreen } from "@/screens/privacy/PrivacyScreen";

export const metadata: Metadata = { title: "개인정보 처리방침 | 고양이 오락실 한판하냥" };

// P-01 개인정보 처리방침(로그인 없이 열림)
export default function PrivacyPage() {
  return <PrivacyScreen />;
}
