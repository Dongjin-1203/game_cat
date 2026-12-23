import { apiBaseUrl } from "@/lib/api-base-url";

// 개발 환경이 뜨는지 확인하는 임시 화면. 실제 화면은 2-1단계에서 Front가 만든다.
export default function Home() {
  return (
    <main>
      <h1>game_cat</h1>
      <p>웹 개발 환경이 실행 중입니다.</p>
      <p>
        API 주소: <code>{apiBaseUrl()}</code>
      </p>
    </main>
  );
}
