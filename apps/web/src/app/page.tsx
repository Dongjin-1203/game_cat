import Link from "next/link";

import { Button } from "@/components/ui/button";

// Temporary landing page for M1. The dashboard home (docs/design.md 5-1) comes in M3.
export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col items-start justify-center gap-6 px-6 py-16">
      <p className="text-label-2 text-muted-foreground">game_cat</p>
      <h1 className="text-title-1">Volley Cat</h1>
      <p className="text-body-1 text-muted-foreground">
        네트를 사이에 두고 AI 고양이와 1:1 배구 대결을 펼쳐 보세요. 먼저 15점을 내면 이깁니다.
      </p>
      <Button size="lg" asChild>
        <Link href="/play">빠른 대전</Link>
      </Button>
    </main>
  );
}
