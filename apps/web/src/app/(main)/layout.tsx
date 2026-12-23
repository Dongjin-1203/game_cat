import { Shell } from "@/components/shell/Shell";

export default function MainLayout({ children }: { children: React.ReactNode }) {
  return <Shell>{children}</Shell>;
}
