// P-01 본문. 법적 효력이 있는 문구라 임의로 바꾸지 않는다. 빈칸은 7단계에서 채운다(배포 전 0건).
import type { ReactNode } from "react";

import { PolicyTable } from "./PolicyTable";

export const policyLinkClass =
  "text-foreground underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** 아직 정하지 않은 값. 화면에 "【빈칸: 항목명】"으로 보인다. */
export function Blank({ name }: { name: string }) {
  return <mark className="bg-highlight text-foreground">{`【빈칸: ${name}】`}</mark>;
}

function P({ children }: { children: ReactNode }) {
  return <p className="m-0">{children}</p>;
}

function Bullets({ children }: { children: ReactNode }) {
  return <ul className="m-0 flex list-disc flex-col gap-2 pl-6">{children}</ul>;
}

export interface PolicySection {
  /** 목차 링크가 가리키는 제목의 id. */
  id: string;
  title: string;
  /** 근거 조항. */
  basis?: string;
  body: ReactNode;
}

export const POLICY_INTRO = (
  <>
    <P>
      <Blank name="운영자 이름" />
      (서비스 이름: game_cat)은 「개인정보 보호법」 제30조에 따라, 어떤 개인정보를 왜 쓰고 언제 지우는지 알려 드리기 위해 이
      처리방침을 공개합니다. 서비스에 필요한 최소한의 정보만 처리합니다.
    </P>
    <P>
      이 문서에서 <strong>회원</strong>은 구글 계정으로 로그인한 사람, <strong>게스트</strong>는 로그인하지 않고 경기하는
      사람입니다.
    </P>
  </>
);

const CONTRACT = "법 제15조 제1항 제4호(계약 이행)";
const SAME = "같은 호";

export const POLICY_SECTIONS: readonly PolicySection[] = [
  {
    id: "purpose",
    title: "개인정보를 처리하는 목적",
    basis: "법 제30조 제1항 제1호",
    body: (
      <>
        <P>아래 목적으로만 씁니다. 목적이 바뀌면 필요한 조치를 하고 이 처리방침을 고칩니다.</P>
        <ol className="m-0 flex list-decimal flex-col gap-2 pl-6">
          <li>
            <strong>로그인과 회원 관리:</strong> 회원을 알아보고 로그인 상태를 유지합니다. 삭제 같은 요청을 받았을 때 본인인지
            확인합니다.
          </li>
          <li>
            <strong>경기와 전적:</strong> 경기 결과를 저장하고, 내 전적과 실력 점수(Elo)를 보여 줍니다. 게스트가 로그인하면
            게스트 기록을 계정으로 옮깁니다.
          </li>
          <li>
            <strong>리더보드:</strong> 순위를 매겨 누구나 볼 수 있게 공개합니다.
          </li>
          <li>
            <strong>경기 검증과 다시 보기:</strong> 경기 입력 기록(원본 리플레이)으로 결과가 맞는지 확인하고, 회원에게 자기
            경기를 다시 보여 줍니다. 다시 보기는 원본 리플레이를 보관하는 60일 안에서만 할 수 있습니다.
          </li>
          <li>
            <strong>과도한 요청 막기:</strong> 짧은 시간에 너무 많은 요청이 오면 잠시 제한합니다.
          </li>
          <li>
            <strong>문의 처리:</strong> 개인정보 관련 요청을 받고 결과를 알려 드립니다.
          </li>
          <li>
            <strong>AI 학습:</strong> AI 학습용 사본은 지금 만들지 않습니다. 만들게 되면 누구 것인지 알아볼 수 없게 바꾼 사본만 쓰고,
            미리 알려 드립니다.
          </li>
        </ol>
      </>
    ),
  },
  {
    id: "items",
    title: "처리하는 개인정보 항목",
    basis: "법 제30조 제1항 제8호, 시행령 제31조 제1항 제1호, 법 제22조 제3항",
    body: (
      <>
        <P>동의를 받아 처리하는 항목은 없습니다. 아래 항목은 표에 적은 법적 근거에 따라 동의 없이 처리합니다.</P>
        <PolicyTable
          caption="처리하는 개인정보 항목과 법적 근거"
          headers={["구분", "항목", "법적 근거"]}
          rows={[
            {
              key: "member",
              cells: [
                "회원 정보",
                "구글 계정 고유번호, 이메일을 알아볼 수 없게 바꾼 값(이메일 확인값)과 그 키 번호, 닉네임, 회원 번호, 가입·수정 시각, 약관 동의 시각",
                CONTRACT,
              ],
            },
            {
              key: "session",
              cells: [
                "로그인 상태",
                "로그인 확인값을 알아볼 수 없게 바꾼 값, 로그인 시각, 만료 시각, 로그인할 때 연결돼 있던 게스트 번호",
                SAME,
              ],
            },
            {
              key: "guest",
              cells: [
                "게스트 정보",
                "게스트 번호, 게스트 확인값을 알아볼 수 없게 바꾼 값, 만든 시각. 로그인해서 기록을 계정으로 옮기면 바로 지웁니다",
                SAME,
              ],
            },
            {
              key: "matches",
              cells: [
                "경기 기록",
                "경기 번호, 회원 또는 게스트 번호, 상대 AI, 시작·제출 시각과 제출 기한, 진행 상태, 승패, 점수, 득점 순서와 시점, 경기 길이, 버틴 시간, 최고 기록 여부, 경기 전후 Elo, 경기 조건(규칙 버전, 시작값, 진영), 중복 제출 확인값",
                SAME,
              ],
            },
            {
              key: "ranking",
              cells: ["순위 정보(회원)", "Elo, 경기 수, 최고 버틴 시간, 마지막으로 반영된 시각", SAME],
            },
            {
              key: "replay",
              cells: [
                "원본 리플레이",
                "순간마다 누른 조작 입력, 경기 조건(게임, 규칙 버전, 시작값), 상대 AI 정보, 점수, 버틴 시간, 끝난 이유. 파일에 이름이나 닉네임은 없지만 경기 번호로 회원이나 게스트와 이어집니다",
                SAME,
              ],
            },
            {
              key: "rate-limit",
              cells: [
                "요청 제한",
                "IP 주소(인터넷 접속 주소), 회원·게스트·경기 요청 횟수와 시간대",
                "법 제15조 제1항 제6호(정당한 이익)",
              ],
            },
            { key: "access-log", cells: ["서버 접속 기록", "IP 주소, 요청한 주소, 요청 결과, 경기 번호", SAME] },
            {
              key: "inquiry",
              cells: [
                "문의",
                "문의한 이메일 주소와 내용, 요청일, 처리일, 회원 번호, 처리 범위",
                "법 제15조 제1항 제4호, 제35조~제38조",
              ],
            },
          ]}
        />
        <P>
          <strong>구글에서 받는 정보:</strong> 로그인하면 구글이 만든 로그인 확인서(ID 토큰)를 받습니다. 여기서 계정 고유번호와
          이메일을 확인합니다. 이메일 원문은 저장하지 않고, 되돌리기 어려운 값(HMAC)으로 바꿔 저장합니다. 확인서에 이름과 프로필
          사진이 들어 있어도 저장하지 않습니다. 구글 비밀번호는 받지 않습니다.
        </P>
        <P>
          <strong>누구나 볼 수 있는 정보:</strong> 닉네임이 있고 순위에 반영된 경기가 5판 이상인 회원은 리더보드에 나옵니다. 순위,
          닉네임, Elo, 경기 수, 승률, 최고 버틴 시간, AI에게 이긴 적이 있는지가 공개됩니다. 닉네임에 실명이나 연락처를 쓰지
          마세요.
        </P>
        <P>
          <strong>내 기기에만 남는 정보:</strong> 마지막으로 고른 상대 AI를 브라우저 저장 공간(<code>gc.last_opponent</code>)에
          기억합니다. 서버로 보내지 않으며, 브라우저에서 사이트 데이터를 지우면 없어집니다.
        </P>
        <P>
          <strong>저장을 기다리는 경기 결과:</strong> 연결이 끊기거나 로그인이 만료돼도 경기 결과를 다시 보낼 수 있게, 서버에 저장될
          때까지 브라우저 저장 공간(<code>gc.pending_results</code>)에 둡니다. 경기 번호, 조작 입력, 경기 조건, 끝난 이유, 보관한
          시각이 들어 있습니다. 보낼 계정을 확인하려고 회원 ID도 함께 저장합니다. 결과가 서버에 저장되면 바로 지웁니다. 보관 기간은 24시간이고, 지난 결과는 다음에 사이트를
          열 때 지웁니다.
        </P>
        <P>
          <strong>로그아웃 표시:</strong> 로그아웃이 서버에 전달되지 않았을 때 다시 보내려고 브라우저 저장 공간(
          <code>gc.logged_out</code>)에 표시를 남깁니다. 누구인지 알 수 있는 정보는 없고, 로그아웃이 끝나면 지웁니다.
        </P>
      </>
    ),
  },
  {
    id: "retention",
    title: "처리와 보유 기간",
    basis: "법 제30조 제1항 제2호",
    body: (
      <PolicyTable
        caption="항목별 보유 기간"
        headers={["항목", "보유 기간"]}
        rows={[
          { key: "member", cells: ["회원 정보, 순위 정보, 회원의 경기 기록", "회원 탈퇴(계정 삭제) 때까지"] },
          { key: "replay", cells: ["원본 리플레이", <strong key="period">경기 시작일부터 60일</strong>] },
          { key: "session", cells: ["로그인 상태", "로그인한 때부터 30일. 로그아웃하면 바로 삭제"] },
          {
            key: "guest",
            cells: [
              "게스트 정보, 게스트의 경기 기록",
              "마지막 경기 뒤 60일. 게스트 정보는 로그인해서 기록을 계정으로 옮기면 바로 지웁니다",
            ],
          },
          {
            key: "rate-limit",
            cells: ["요청 제한용 IP 주소와 요청 횟수", <Blank key="blank" name="요청 제한 기록 보유 기간" />],
          },
          { key: "access-log", cells: ["서버 접속 기록", <Blank key="blank" name="접속 기록 보유 기간" />] },
          { key: "inquiry", cells: ["문의 메일과 처리 기록", "처리를 마친 뒤 1년"] },
        ]}
      />
    ),
  },
  {
    id: "destruction",
    title: "파기 절차와 방법",
    basis: "법 제30조 제1항 제3호의2, 제21조, 시행령 제16조",
    body: (
      <Bullets>
        <li>
          <strong>절차:</strong> 보유 기간이 끝나거나 삭제 요청을 처리하면 지체 없이 지웁니다. 기간이 정해진 정보는 매일 도는
          정리 작업이 대상을 골라 지웁니다.
        </li>
        <li>
          <strong>방법:</strong> 전자 파일과 데이터베이스 기록은 복구할 수 없게 지웁니다. 종이 문서는 만들지 않습니다.
        </li>
        <li>다른 법에 따라 따로 보관하는 개인정보는 없습니다.</li>
      </Bullets>
    ),
  },
  {
    id: "sharing",
    title: "제3자 제공, 처리 위탁, 국외 이전",
    body: (
      <>
        <P>
          <strong>제3자 제공 (법 제30조 제1항 제3호):</strong> 개인정보를 다른 회사나 사람에게 주지 않습니다. 다만 법에 따른
          요구가 있으면 그 범위에서 제공할 수 있습니다. 리더보드 공개는 2번에서 설명했습니다.
        </P>
        <P>
          <strong>구글 로그인:</strong> 구글에 개인정보 처리를 맡긴 것(위탁)이 아닙니다. 이용자가 구글 화면에서 직접 로그인하고,
          저희는 그 결과를 받아 확인합니다. 이때 구글이 직접 처리하는 정보에는{" "}
          <a href="https://policies.google.com/privacy" className={policyLinkClass}>
            구글 개인정보처리방침
          </a>
          이 적용됩니다.
        </P>
        <P>
          <strong>처리 위탁 (법 제30조 제1항 제4호, 제26조):</strong>
        </P>
        <PolicyTable
          caption="처리 위탁"
          headers={["맡는 곳", "맡기는 일"]}
          rows={[{ key: "blank", cells: [<Blank key="who" name="맡는 곳" />, <Blank key="what" name="맡기는 일" />] }]}
        />
        <P>
          <strong>국외 이전 (시행령 제31조 제1항 제2호, 법 제28조의8):</strong> <Blank name="국외 이전 내용" />
        </P>
      </>
    ),
  },
  {
    id: "rights",
    title: "이용자의 권리와 행사 방법",
    basis: "법 제30조 제1항 제5호, 제35조~제38조, 시행령 제41조~제46조",
    body: (
      <Bullets>
        <li>
          <strong>할 수 있는 요구:</strong> 내 개인정보 보기(열람), 고치기(정정), 지우기(삭제), 처리 멈추기(처리정지). 회원은
          계정도 삭제할 수 있습니다.
        </li>
        <li>
          <strong>방법:</strong> 아래 두 가지 중 편한 쪽을 쓰면 됩니다.
          <ul className="mt-2 mb-0 flex list-[circle] flex-col gap-2 pl-6">
            <li>
              <strong>계정 화면:</strong> 로그인한 뒤 계정 화면에서 계정이나 기록을 직접 삭제할 수 있습니다.
            </li>
            <li>
              <strong>메일:</strong> <Blank name="문의 메일" />로 보내 주세요. 열람, 정정, 삭제, 처리정지를 모두 요구할 수
              있습니다.
            </li>
          </ul>
        </li>
        <li>회원의 전적과 순위는 로그인한 뒤 화면에서 바로 볼 수 있습니다.</li>
        <li>
          <strong>본인 확인:</strong> 계정 화면에서는 로그인으로 확인합니다. 메일로 요구할 때는 로그인에 쓰는 구글 계정의 이메일
          주소로 보내 주세요. 그 주소로 회원을 찾고, 회신해 본인인지 확인합니다. 회원을 찾지 못하면 한 번 로그인한 뒤 다시 요청해
          달라고 안내합니다.
        </li>
        <li>
          <strong>처리 기한:</strong> 메일로 요구하면 받은 날부터 10일 안에 결과를 알려 드립니다. 들어 드릴 수 없으면 이유와
          이의를 제기하는 방법을 알려 드립니다.
        </li>
        <li>
          <strong>삭제 범위:</strong> 기록을 삭제하면 원본 리플레이, 경기 기록, 순위 정보를 지웁니다. 계정을 삭제하면 회원 정보와
          로그인 상태도 지웁니다. 리더보드에서도 빠집니다.
        </li>
        <li>
          <strong>삭제해도 남는 것:</strong> 아래 기록은 기록이나 계정을 삭제해도 바로 지우지 않고, 적힌 기간이 지나면 지웁니다. AI
          상대의 Elo도 그대로 남습니다.
          <ul className="mt-2 mb-0 flex list-[circle] flex-col gap-2 pl-6">
            <li>
              서버 접속 기록(IP 주소, 경기 번호): <Blank name="접속 기록 보유 기간" />
            </li>
            <li>
              요청 제한용 IP 주소와 요청 횟수: <Blank name="요청 제한 기록 보유 기간" />
            </li>
            <li>
              백업에 들어 있는 기록: <Blank name="백업 보유 기간" />
            </li>
            <li>문의 메일과 처리 기록: 처리를 마친 뒤 1년</li>
          </ul>
        </li>
        <li>
          <strong>AI 학습용 사본:</strong> 지금 만들지 않습니다. 그래서 삭제한 뒤 AI 학습용으로 남는 기록도 없습니다. 만들게 되면
          누구 것인지 알아볼 수 없게 바꾼 사본만 쓰고, 미리 알려 드립니다.
        </li>
        <li>
          <strong>대리인:</strong> 법정대리인이나 위임받은 사람도 요구할 수 있습니다. 이때 위임장 같은 확인 자료를 요청할 수
          있습니다.
        </li>
        <li>
          <strong>게스트:</strong> 이름이나 이메일을 받지 않아 어느 기록이 누구 것인지 메일만으로 확인하기 어렵습니다. 로그인해
          기록을 계정으로 옮기면 위 방법으로 지울 수 있습니다. 옮기지 않은 기록은 마지막 경기 뒤 60일이 지나면 지웁니다.
        </li>
        <li>법 제35조 제4항과 제37조 제2항에 해당하면 열람이나 처리정지가 제한될 수 있습니다.</li>
      </Bullets>
    ),
  },
  {
    id: "safety",
    title: "안전성 확보 조치",
    basis: "시행령 제31조 제1항 제3호, 법 제29조, 시행령 제30조",
    body: (
      <Bullets>
        <li>
          <strong>저장하지 않기:</strong> 비밀번호, 이메일 원문, 구글 이름과 프로필 사진은 저장하지 않습니다.
        </li>
        <li>
          <strong>바꿔서 저장하기:</strong> 이메일은 비밀 키로, 로그인·게스트 확인값은 원래 값을 알기 어려운 방식(해시)으로 바꿔
          저장합니다.
        </li>
        <li>
          <strong>접근 제한:</strong> 전적과 리플레이는 로그인한 본인 것만 볼 수 있습니다.
        </li>
        <li>
          <strong>쿠키 보호:</strong> 화면의 스크립트가 쿠키를 읽지 못하게 하고, 암호화된 연결에서만 보냅니다.
        </li>
        <li>
          <strong>요청 제한과 출처 확인:</strong> 지나치게 많은 요청을 막고, 정보를 바꾸는 요청은 허용한 웹사이트에서 왔는지
          확인합니다.
        </li>
        <li>
          <Blank name="운영 환경의 안전조치" />
        </li>
      </Bullets>
    ),
  },
  {
    id: "cookies",
    title: "쿠키 설치·운영과 거부",
    basis: "법 제30조 제1항 제7호",
    body: (
      <>
        <P>
          쿠키는 웹사이트가 브라우저에 저장하는 작은 정보입니다. 아래 두 개만 쓰며, 광고나 방문 분석용 쿠키는 쓰지 않습니다.
        </P>
        <PolicyTable
          caption="쓰는 쿠키"
          headers={["쿠키 이름", "쓰는 곳", "기간"]}
          rows={[
            {
              key: "session",
              cells: [<code key="name">__Host-gc_session</code>, "회원의 로그인 상태 유지", "30일. 로그아웃하면 삭제"],
            },
            {
              key: "guest",
              cells: [
                <code key="name">__Host-gc_guest</code>,
                "게스트 경기를 이 브라우저와 연결하고, 로그인할 때 계정으로 옮기기. 게스트로 첫 경기를 시작할 때 만들어짐",
                "1년. 기록을 계정으로 옮기면 삭제",
              ],
            },
          ]}
        />
        <P>
          <strong>거부하는 방법:</strong> 브라우저 설정에서 쿠키를 지우거나 막을 수 있습니다. 메뉴 이름은 버전에 따라 다를 수
          있습니다.
        </P>
        <Bullets>
          <li>크롬: 설정 &gt; 개인정보 보호 및 보안</li>
          <li>엣지: 설정 &gt; 개인 정보, 검색 및 서비스 &gt; 쿠키</li>
          <li>아이폰 사파리: 설정 &gt; 앱 &gt; Safari &gt; 고급 &gt; 모든 쿠키 차단</li>
        </Bullets>
        <P>
          <strong>거부하면:</strong> 로그인할 수 없고, 게스트 경기의 결과도 저장되지 않습니다. 게스트 쿠키를 지우면 그동안의 게스트
          기록을 계정으로 옮길 수 없습니다. 쿠키를 지워도 서버에 있는 기록은 바로 지워지지 않고 3번의 기간을 따릅니다.
        </P>
      </>
    ),
  },
  {
    id: "children",
    title: "만 14세 미만 아동의 개인정보",
    basis: "법 제22조의2",
    body: (
      <Bullets>
        <li>나이를 묻거나 확인하지 않습니다. 그래서 이용자가 만 14세 미만인지 알 수 없습니다.</li>
        <li>
          동의를 받아 처리하는 항목이 없어 법정대리인의 동의도 따로 받지 않습니다. 앞으로 동의가 필요한 항목이 생기면 만 14세
          미만은 법정대리인의 동의를 먼저 받겠습니다.
        </li>
        <li>법정대리인은 6번의 방법으로 아동의 개인정보를 보거나, 고치거나, 지워 달라고 요구할 수 있습니다.</li>
      </Bullets>
    ),
  },
  {
    id: "contact",
    title: "개인정보 보호책임자와 문의처",
    basis: "법 제30조 제1항 제6호, 제31조",
    body: (
      <>
        <Bullets>
          <li>
            개인정보 보호책임자: <Blank name="보호책임자 이름" />
          </li>
          <li>
            연락처: <Blank name="문의 메일" />, <Blank name="전화번호" />
          </li>
        </Bullets>
        <P>다른 기관의 도움이 필요하면 아래에 문의할 수 있습니다.</P>
        <Bullets>
          <li>개인정보 분쟁조정위원회: 1833-6972 (www.kopico.go.kr)</li>
          <li>개인정보침해 신고센터: 118 (privacy.kisa.or.kr)</li>
          <li>경찰청: 182 (ecrm.police.go.kr)</li>
        </Bullets>
      </>
    ),
  },
  {
    id: "changes",
    title: "처리방침 변경과 시행일",
    basis: "법 제30조 제2항, 시행령 제31조 제2항",
    body: (
      <Bullets>
        <li>
          이 처리방침은 <Blank name="시행일" />부터 적용합니다.
        </li>
        <li>
          내용이 바뀌면 바뀐 내용과 시행일을 이 화면에 알리고, 이전 처리방침도 볼 수 있게 둡니다. 항목이나 목적처럼 중요한 내용이
          바뀌면 바뀌기 전과 후를 비교해 보여 드립니다.
        </li>
        <li>이전 처리방침: 없음(첫 버전)</li>
      </Bullets>
    ),
  },
];
