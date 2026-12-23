import { ReplayScreen } from "@/screens/replay/ReplayScreen";

// V-01 리플레이 재생
export default async function ReplayPage({ params }: PageProps<"/records/[matchId]/replay">) {
  const { matchId } = await params;
  return <ReplayScreen matchId={matchId} />;
}
