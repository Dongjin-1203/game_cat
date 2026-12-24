import { Shell } from "@/components/shell/Shell";
import { AccountDeletedNotice } from "@/screens/account/AccountDeletedNotice";

export default function MainLayout({ children }: { children: React.ReactNode }) {
  return (
    <AccountDeletedNotice>
      <Shell>{children}</Shell>
    </AccountDeletedNotice>
  );
}
