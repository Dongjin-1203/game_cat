// openapi.yaml에서 만든 가데이터가 커밋된 파일과 같은지 확인한다(명세가 바뀌면 npm run api:types와 npm run api:mock).
// 타입(schema.d.ts)은 CI openapi.yaml contract job이 openapi.yaml과 대조한다.
// 예시가 스키마와 어긋나면 examples.gen.ts의 satisfies가 타입 검사(npm run typecheck)에서 실패한다.
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { EXAMPLES_OUT, SPEC_PATH, generateExamples } from "../../../scripts/gen-mock.mjs";

const read = (path: string) => readFileSync(path, "utf8").replace(/\r\n/g, "\n");

describe("openapi.yaml 생성물", () => {
  it("가데이터(examples.gen.ts)가 openapi.yaml 예시와 같다", () => {
    expect(read(EXAMPLES_OUT)).toBe(generateExamples(read(SPEC_PATH)));
  });
});
