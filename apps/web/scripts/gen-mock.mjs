// openapi.yaml 각 응답의 `examples`로 화면용 가데이터를 만든다. 손으로 고치지 않는다.
//   npm run api:mock        → src/lib/api/examples.gen.ts 생성
//   npm run api:mock:check  → 생성 결과가 커밋된 파일과 다르면 실패(테스트용)
//
// 타입은 `npm run api:types`가 만드는 src/lib/api/schema.d.ts 하나를 쓴다(CI openapi.yaml contract가 대조).
// 예시마다 응답 스키마 타입으로 `satisfies`를 붙이므로, 예시가 스키마와 어긋나면 타입 검사가 실패한다.
// openapi.yaml을 바꾸면 api:types와 api:mock을 둘 다 다시 돌린다.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { parse } from "yaml";

const here = dirname(fileURLToPath(import.meta.url));
const webRoot = resolve(here, "..");
export const SPEC_PATH = resolve(webRoot, "../../openapi.yaml");
export const EXAMPLES_OUT = resolve(webRoot, "src/lib/api/examples.gen.ts");

const HEADER = "// 자동 생성 파일. 손으로 고치지 않는다. 원본: openapi.yaml, 명령: npm run api:mock\n";

/** `#/components/...` 참조를 따라간다. */
function deref(spec, node) {
  let current = node;
  while (current && typeof current === "object" && typeof current.$ref === "string") {
    const path = current.$ref.replace(/^#\//, "").split("/");
    current = path.reduce((acc, key) => acc?.[key], spec);
  }
  return current;
}

/** 응답 스키마의 타입 이름. 컴포넌트 참조가 아니면 null(타입 검사 없이 옮긴다). */
function schemaTypeName(schema) {
  const ref = schema?.$ref;
  if (typeof ref !== "string" || !ref.startsWith("#/components/schemas/")) return null;
  return ref.slice("#/components/schemas/".length);
}

export function generateExamples(specText) {
  const spec = parse(specText);
  const lines = [
    HEADER.trimEnd(),
    'import type { components } from "./schema";',
    "",
    'type S = components["schemas"];',
    "",
    "/** operationId → HTTP 상태 → 예시 이름 → 응답 본문 */",
    "export const apiExamples = {",
  ];
  for (const pathItem of Object.values(spec.paths ?? {})) {
    for (const [method, op] of Object.entries(pathItem)) {
      if (!["get", "post", "put", "patch", "delete"].includes(method)) continue;
      if (!op?.operationId) continue;
      const statusLines = [];
      for (const [status, rawResponse] of Object.entries(op.responses ?? {})) {
        const response = deref(spec, rawResponse);
        const media = response?.content?.["application/json"];
        if (!media?.examples) continue;
        const typeName = schemaTypeName(media.schema);
        const exampleLines = [];
        for (const [name, rawExample] of Object.entries(media.examples)) {
          const example = deref(spec, rawExample);
          if (!example || !("value" in example)) continue;
          const value = JSON.stringify(example.value);
          const typed = typeName ? `${value} satisfies S[${JSON.stringify(typeName)}]` : value;
          exampleLines.push(`      ${JSON.stringify(name)}: ${typed},`);
        }
        if (exampleLines.length === 0) continue;
        statusLines.push(`    ${JSON.stringify(status)}: {`, ...exampleLines, "    },");
      }
      if (statusLines.length === 0) continue;
      lines.push(`  ${op.operationId}: {`, ...statusLines, "  },");
    }
  }
  lines.push("};", "");
  return lines.join("\n");
}

async function main() {
  const check = process.argv.includes("--check");
  const specText = readFileSync(SPEC_PATH, "utf8");
  const outputs = [[EXAMPLES_OUT, generateExamples(specText)]];
  let stale = false;
  for (const [file, content] of outputs) {
    if (check) {
      let current = "";
      try {
        current = readFileSync(file, "utf8");
      } catch {
        current = "";
      }
      if (current.replace(/\r\n/g, "\n") !== content) {
        console.error(`생성 결과와 다릅니다: ${file}. npm run api:mock을 실행하세요.`);
        stale = true;
      }
    } else {
      writeFileSync(file, content);
      console.log(`생성: ${file}`);
    }
  }
  if (stale) process.exit(1);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await main();
}
