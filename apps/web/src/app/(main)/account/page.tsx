import type { Metadata } from "next";

import { AccountScreen } from "@/screens/account/AccountScreen";

export const metadata: Metadata = { title: "계정 관리 | 고양이 오락실 한판하냥" };

// A-01 계정 관리(기록 삭제, 계정 삭제)
export default function AccountPage() {
  return <AccountScreen />;
}
