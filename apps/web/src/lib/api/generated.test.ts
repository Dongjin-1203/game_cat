// openapi.yaml에서 만든 타입·가데이터가 커밋된 파일과 같은지 확인한다(명세가 바뀌면 npm run gen:api).
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

import { EXAMPLES_OUT, SCHEMA_OUT, SPEC_PATH, generateExamples, generateSchema } from "../../../scripts/gen-api.mjs";

const read = (path: string) => readFileSync(path, "utf8").replace(/\r\n/g, "\n");

describe("openapi.yaml 생성물", () => {
  const spec = read(SPEC_PATH);

  it("타입(schema.gen.ts)이 openapi.yaml과 같다", async () => {
    expect(read(SCHEMA_OUT)).toBe(await generateSchema(spec));
  });

  it("가데이터(examples.gen.ts)가 openapi.yaml 예시와 같다", () => {
    expect(read(EXAMPLES_OUT)).toBe(generateExamples(spec));
  });
});
