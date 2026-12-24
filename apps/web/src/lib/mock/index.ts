// 가데이터의 입구. 제품 코드는 여기로만 가데이터를 부른다.
// 가데이터 모드가 아닌 빌드에서는 next.config.ts가 이 모듈을 disabled.ts로 바꾼다.
export { mockFinishedMatch } from "./finished-match";
export { createMockApp, type MockApp } from "./mock-app";
