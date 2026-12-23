"""`openapi.yaml`(명세)과 FastAPI가 만든 API 문서(구현)를 대조한다.

실행: 저장소 루트에서 `uv run --project apps/api python apps/api/scripts/check_openapi.py`

동작
- `openapi.yaml`이 없으면: 1-1단계 확정 전으로 보고 대조를 건너뛴다(성공). `--strict`면 실패.
- 있으면: 명세를 OpenAPI 형식으로 검증한 뒤 구현과 엔드포인트 단위로 대조한다.
  - 구현에만 있는 엔드포인트: 항상 실패(명세에 없는 API를 만들지 않는다).
  - 명세에만 있는 엔드포인트: 경고. 2단계 구현 중에는 아직 없을 수 있다. `--strict`면 실패.
  - 양쪽에 있는 엔드포인트: 파라미터(위치·이름·필수 여부), 요청 본문(필수 여부·형식),
    응답 상태 코드를 비교해 다르면 실패. FastAPI가 자동으로 붙이는 422는 명세에 없어도 경고만 한다.
- 비교하지 않는 것(2단계 보강 항목): 요청·응답 스키마의 필드와 타입, 파라미터 타입,
  `security`, 응답 content-type, 422 오류 응답 본문 형식, 응답 헤더, `default` 응답, `deprecated`.

`--strict`(또는 환경 변수 `OPENAPI_STRICT=true`)는 2단계 완료 판정 때 켠다.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from openapi_spec_validator import validate

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SPEC = REPO_ROOT / "openapi.yaml"
HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
AUTO_VALIDATION_STATUS = "422"


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked: int = 0


def _normalize_path(path: str) -> str:
    # 경로 변수 이름은 요청 형태에 영향이 없으므로 `{}`로 맞춘다. 예: /matches/{match_id} -> /matches/{}
    return re.sub(r"\{[^}]+\}", "{}", path)


def _resolve(doc: dict[str, Any], node: Any) -> Any:
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            raise ValueError(f"외부 $ref는 지원하지 않습니다: {ref}")
        target: Any = doc
        for part in ref[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        node = target
    return node


def _merge_parameters(
    doc: dict[str, Any], shared: list[Any], own: list[Any]
) -> list[dict[str, Any]]:
    """path 수준 파라미터에 operation 수준을 덮어쓴다. OpenAPI 규칙대로 (in, name)이 같으면 operation이 이긴다."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in list(shared) + list(own):
        p = _resolve(doc, raw)
        merged[(p["in"], p["name"])] = p
    return list(merged.values())


def _operations(doc: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for path, item in (doc.get("paths") or {}).items():
        item = _resolve(doc, item)
        shared = item.get("parameters", [])
        for method in HTTP_METHODS:
            if method in item:
                op = dict(item[method])
                op["parameters"] = _merge_parameters(doc, shared, op.get("parameters", []))
                result[(method.upper(), _normalize_path(path))] = op
    return result


def _parameters(doc: dict[str, Any], op: dict[str, Any]) -> set[tuple[str, str, bool]]:
    params = set()
    for raw in op.get("parameters", []):
        p = _resolve(doc, raw)
        name = "{}" if p["in"] == "path" else p["name"]
        if p["in"] == "header":
            name = name.lower()
        params.add((p["in"], name, bool(p.get("required", p["in"] == "path"))))
    return params


def _request_body(doc: dict[str, Any], op: dict[str, Any]) -> tuple[bool, tuple[str, ...]] | None:
    body = op.get("requestBody")
    if body is None:
        return None
    body = _resolve(doc, body)
    return bool(body.get("required", False)), tuple(sorted(body.get("content", {})))


def compare(spec: dict[str, Any], impl: dict[str, Any], *, strict: bool = False) -> Report:
    report = Report()
    spec_ops = _operations(spec)
    impl_ops = _operations(impl)

    for key in sorted(impl_ops.keys() - spec_ops.keys()):
        report.errors.append(f"{key[0]} {key[1]}: 구현에만 있다(openapi.yaml에 없음)")
    for key in sorted(spec_ops.keys() - impl_ops.keys()):
        message = f"{key[0]} {key[1]}: 명세에만 있다(아직 구현 안 됨)"
        (report.errors if strict else report.warnings).append(message)

    for key in sorted(spec_ops.keys() & impl_ops.keys()):
        report.checked += 1
        label = f"{key[0]} {key[1]}"
        s_op, i_op = spec_ops[key], impl_ops[key]

        s_params, i_params = _parameters(spec, s_op), _parameters(impl, i_op)
        if s_params != i_params:
            report.errors.append(
                f"{label}: 파라미터가 다르다 "
                f"(명세에만 {sorted(s_params - i_params)}, 구현에만 {sorted(i_params - s_params)})"
            )

        s_body, i_body = _request_body(spec, s_op), _request_body(impl, i_op)
        if s_body != i_body:
            report.errors.append(f"{label}: 요청 본문이 다르다 (명세 {s_body}, 구현 {i_body})")

        s_codes = {str(c) for c in s_op.get("responses", {})}
        i_codes = {str(c) for c in i_op.get("responses", {})}
        if AUTO_VALIDATION_STATUS in i_codes - s_codes:
            report.warnings.append(f"{label}: 구현의 자동 422 응답이 명세에 없다")
            i_codes.discard(AUTO_VALIDATION_STATUS)
        if s_codes != i_codes:
            report.errors.append(
                f"{label}: 응답 코드가 다르다 "
                f"(명세에만 {sorted(s_codes - i_codes)}, 구현에만 {sorted(i_codes - s_codes)})"
            )
    return report


def _load_impl() -> dict[str, Any]:
    from game_cat_api.main import app

    return app.openapi()


def _summary(lines: list[str]) -> None:
    print("\n".join(lines))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC)
    parser.add_argument(
        "--strict",
        action="store_true",
        default=os.environ.get("OPENAPI_STRICT", "").lower() in {"1", "true"},
    )
    args = parser.parse_args(argv)

    lines = ["### openapi.yaml 대조", ""]
    if not args.spec.exists():
        lines.append(f"- `{args.spec.name}`이 아직 없다(1-1단계 확정 전). 대조를 건너뛴다.")
        _summary(lines)
        return 1 if args.strict else 0

    spec = yaml.safe_load(args.spec.read_text(encoding="utf-8"))
    try:
        validate(spec)
    except Exception as exc:  # 검증기는 여러 종류의 예외를 낸다
        lines.append(f"- 실패: `{args.spec.name}`이 OpenAPI 형식에 맞지 않다: {exc}")
        _summary(lines)
        return 1

    impl = _load_impl()
    validate(impl)
    report = compare(spec, impl, strict=args.strict)

    lines.append(f"- 모드: {'strict(2단계 완료 판정)' if args.strict else '기본'}")
    lines.append(f"- 양쪽에 있어 비교한 엔드포인트: {report.checked}개")
    lines += [f"- 실패: {e}" for e in report.errors]
    lines += [f"- 경고: {w}" for w in report.warnings]
    lines.append(f"- 결과: {'실패' if report.errors else '통과'}")
    _summary(lines)
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
