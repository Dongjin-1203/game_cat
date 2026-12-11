import type { Metadata } from "next";
import Link from "next/link";

import { VolleyGame } from "@/game/VolleyGame";

export const metadata: Metadata = {
  title: "플레이 · Volley Cat",
};

export default function PlayPage() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-6 py-8">
      <nav className="text-label-2 text-muted-foreground">
        <Link href="/" className="hover:text-foreground">
          game_cat
        </Link>{" "}
        / 플레이
      </nav>
      <h1 className="text-title-2">Volley Cat</h1>
      <VolleyGame />
    </main>
  );
}
