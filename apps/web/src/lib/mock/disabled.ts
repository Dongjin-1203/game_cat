// 가데이터 모드가 아닌 빌드에 들어가는 자리 채움. MOCK_MODE가 false라 불리지 않는다.
import type * as mock from "./index";

function disabled(): never {
  throw new Error("mock mode is disabled in this build");
}

export const createMockApp: typeof mock.createMockApp = disabled;
export const mockFinishedMatch: typeof mock.mockFinishedMatch = disabled;
