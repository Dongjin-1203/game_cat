"use client";

// H-01 홈: 경기 무대, 상대 고르기 팝업(H-01a), 회원 영역. 고르기는 팝업에서만, 시작은 무대의 단추 하나로만 한다.
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { useApp } from "@/components/app/AppProvider";
import { PRIVACY_PATH } from "@/components/common/PrivacyNotice";
import { getLastOpponent, setLastOpponent, subscribeLastOpponent } from "@/lib/last-opponent";
import { useApiQuery } from "@/lib/use-api-query";

import { MemberBand } from "./MemberBand";
import { stageOpponent } from "./opponent-choice";
import { OpponentPicker } from "./OpponentPicker";
import { CHANGE_BUTTON_ID, Stage, START_BUTTON_ID } from "./Stage";

export function HomeScreen() {
  const { client, isMember, hasKeyboard, href } = useApp();
  const router = useRouter();
  const loadOpponents = useCallback(() => client.listOpponents(), [client]);
  const loadMe = useCallback(() => client.getMe(), [client]);
  const opponents = useApiQuery(loadOpponents);
  const me = useApiQuery(loadMe, isMember);
  const remembered = useSyncExternalStore(subscribeLastOpponent, getLastOpponent, () => null);

  const [pickerOpen, setPickerOpen] = useState(false);
  const opener = useRef<HTMLElement | null>(null);

  const list = opponents.state.status === "success" ? opponents.state.data.items : [];
  const opponent = stageOpponent(list, remembered);

  // R-01 "다른 상대"로 오면 "상대 바꾸기"에 초점을 둔다. 팝업을 저절로 열지는 않는다.
  useEffect(() => {
    if (window.location.hash === `#${CHANGE_BUTTON_ID}`) document.getElementById(CHANGE_BUTTON_ID)?.focus();
  }, []);

  return (
    <>
      <Stage
        opponents={opponents.state.status}
        opponent={opponent}
        nickname={isMember && me.state.status === "success" ? me.state.data.nickname : null}
        hasKeyboard={hasKeyboard}
        privacyHref={href(PRIVACY_PATH)}
        pickerOpen={pickerOpen}
        onOpenPicker={(element) => {
          opener.current = element;
          setPickerOpen(true);
        }}
        onStart={() => opponent && router.push(href(`/play?opponent=${encodeURIComponent(opponent.opponent_id)}`))}
      />
      <MemberBand />
      <OpponentPicker
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        opponents={opponents}
        selectedId={opponent?.opponent_id ?? null}
        onPick={(picked) => {
          setLastOpponent(picked.opponent_id);
          setPickerOpen(false);
        }}
        focusAfterPick={() => document.getElementById(START_BUTTON_ID)?.focus()}
        focusAfterCancel={() => opener.current?.focus()}
      />
    </>
  );
}
