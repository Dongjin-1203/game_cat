// 가데이터 모드. `NEXT_PUBLIC_API_MODE=mock`으로 빌드·실행한 때만 켜진다(화면 테스트와 검수 캡처용).
// 값은 빌드 때 정해져서, 보통 빌드에서는 주소에 ?as=member 등을 붙여도 가데이터가 나오지 않는다.
export const MOCK_MODE = process.env.NEXT_PUBLIC_API_MODE === "mock";
