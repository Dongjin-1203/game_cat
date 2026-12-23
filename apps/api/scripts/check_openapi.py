"""`openapi.yaml`(명세)과 FastAPI가 만든 API 문서(구현)를 대조한다.

실행: 저장소 루트에서 `uv run --project apps/api python apps/api/scripts/check_openapi.py`

동작
- `openapi.yaml`이 없으면 대조를 건너뛴다(성공). `--strict`면 실패.
- 있으면 명세와 구현 문서를 각각 OpenAPI 형식으로 검증한 뒤 엔드포인트(메서드·경로) 단위로 대조한다.
  경로는 `servers[0].url`의 경로 부분(예: `/api/v1`)을 앞에 붙인 전체 경로로 맞춘다.
  - 구현에만 있는 엔드포인트: 항상 실패(명세에 없는 API를 만들지 않는다).
  - 명세에만 있는 엔드포인트: 경고(2단계 구현 중). `--strict`면 실패.
  - 양쪽에 있는 엔드포인트는 아래가 하나라도 다르면 실패.
    - 파라미터: 위치·이름·필수 여부·스키마. 경로 변수는 이름 대신 경로 안의 순서로 맞춘다.
    - 요청 본문: 유무, 필수 여부, content-type, 스키마.
    - 응답: 상태 코드(422 포함), 코드별 content-type과 스키마. FastAPI 기본 422(HTTPValidationError)가
      명세의 422(Error)와 모양이 다르면 실패하고 고치는 방법을 알려 준다.
    - security: 인증 요구 조합. 스킴 이름이 아니라 정의(type·in·name·scheme·bearerFormat)로 비교한다.
      작업에 `security`가 없으면 문서 전체의 `security`를 쓴다.
  - 스키마 비교 범위: 필드 이름, 필수 여부, 타입(integer와 number 구분), null 허용, format, enum,
    배열 항목, additionalProperties, anyOf/oneOf/allOf. `$ref`는 풀어서 비교하므로 스키마 이름은 달라도 된다.
- 비교하지 않는 것: 설명·예시·기본값·제목, 값 제약(minLength·maximum·pattern 등), 응답 헤더,
  readOnly/writeOnly, `deprecated`.

`--strict`(또는 환경 변수 `OPENAPI_STRICT=true`)는 2단계에서 명세의 엔드포인트가 모두 구현되면 켠다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from openapi_spec_validator import validate

REPO_ROOT = Path(__file__).resolve().parents[3]
# 컨테이너처럼 저장소 루트가 없는 곳에서는 OPENAPI_SPEC으로 명세 경로를 준다.
DEFAULT_SPEC = Path(os.environ.get("OPENAPI_SPEC") or REPO_ROOT / "openapi.yaml")
HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
SECURITY_FIELDS = ("type", "in", "name", "scheme", "bearerFormat")
PY_TO_JSON_TYPE = {bool: "boolean", int: "integer", float: "number", str: "string"}
# 모양에 영향이 있는 키. 이 키가 없는 `$ref` 옆 값(description 등)은 무시한다.
SHAPE_KEYS = frozenset(
    {
        "type",
        "properties",
        "items",
        "enum",
        "const",
        "anyOf",
        "oneOf",
        "allOf",
        "format",
        "nullable",
    }
)
ANY: dict[str, Any] = {"any": True}

Doc = dict[str, Any]
Shape = dict[str, Any]


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked: int = 0


# ------------------------------------------------------------------ $ref


def _lookup(doc: Doc, ref: str) -> Any:
    if not ref.startswith("#/"):
        raise ValueError(f"외부 $ref는 지원하지 않습니다: {ref}")
    node: Any = doc
    for part in ref[2:].split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def _resolve(doc: Doc, node: Any) -> Any:
    while isinstance(node, dict) and "$ref" in node:
        node = _lookup(doc, node["$ref"])
    return node


# ------------------------------------------------------------------ 스키마 모양


def shape(doc: Doc, schema: Any, seen: tuple[str, ...] = ()) -> Shape:
    """비교용 모양. 표기 차이(`type: [x, 'null']`와 `anyOf: [x, null]`, `$ref` 이름 등)를 없앤다."""
    if schema is None or schema is True or schema == {}:
        return dict(ANY)
    if schema is False:
        return {"never": True}
    if "$ref" in schema:
        ref = schema["$ref"]
        if ref in seen:
            return {"recursive": ref.rsplit("/", 1)[-1]}
        target = shape(doc, _lookup(doc, ref), (*seen, ref))
        rest = {k: v for k, v in schema.items() if k != "$ref"}
        return _combine(target, shape(doc, rest, seen)) if SHAPE_KEYS & rest.keys() else target

    result: Shape = {}
    nullable = bool(schema.get("nullable"))  # OpenAPI 3.0 표기

    types: list[str] | None = None
    if "type" in schema:
        raw = schema["type"]
        types = [raw] if isinstance(raw, str) else list(raw)
        nullable = nullable or "null" in types
        types = [t for t in types if t != "null"]

    values = [schema["const"]] if "const" in schema else schema.get("enum")
    if values is not None:
        nullable = nullable or None in values
        values = [v for v in values if v is not None]
        if types is None:
            types = sorted({PY_TO_JSON_TYPE.get(type(v), "unknown") for v in values})
        result["enum"] = sorted(json.dumps(v, ensure_ascii=False) for v in values)

    if types is None and ("properties" in schema or "additionalProperties" in schema):
        types = ["object"]
    if types is None and "items" in schema:
        types = ["array"]
    if types:
        result["type"] = sorted(types)
    if schema.get("format"):
        result["format"] = schema["format"]

    if "object" in result.get("type", []):
        result["properties"] = {
            name: shape(doc, sub, seen) for name, sub in (schema.get("properties") or {}).items()
        }
        result["required"] = sorted(schema.get("required", []))
        extra = schema.get("additionalProperties", True)
        result["additionalProperties"] = (
            extra if isinstance(extra, bool) else shape(doc, extra, seen)
        )
    if "array" in result.get("type", []):
        result["items"] = shape(doc, schema.get("items"), seen)

    for part in schema.get("allOf", []):
        result = _combine(result, shape(doc, part, seen))

    variants = schema.get("anyOf") or schema.get("oneOf")
    if variants:
        parts = [shape(doc, v, seen) for v in variants]
        nullable = nullable or any(p.get("null") for p in parts)
        parts = [p for p in parts if not p.get("null")]
        if len(parts) == 1:
            result = _combine(result, parts[0])
        elif parts:
            result["anyOf"] = sorted(
                json.dumps(p, sort_keys=True, ensure_ascii=False) for p in parts
            )

    if not result:
        # 타입 정보가 없다. `type: 'null'`만 있었으면 null, 아니면 아무 값.
        return {"null": True} if types == [] and nullable else dict(ANY)
    if nullable:
        result["nullable"] = True
    return result


def _combine(a: Shape, b: Shape) -> Shape:
    if a == ANY:
        return b
    if b == ANY:
        return a
    merged = {**a, **{k: v for k, v in b.items() if k not in ("properties", "required")}}
    if "properties" in a or "properties" in b:
        merged["properties"] = {**a.get("properties", {}), **b.get("properties", {})}
        merged["required"] = sorted(set(a.get("required", [])) | set(b.get("required", [])))
    if a.get("nullable") or b.get("nullable"):
        merged["nullable"] = True
    return merged


def _label(s: Shape) -> str:
    if s.get("any"):
        return "아무 값"
    if "recursive" in s:
        return f"재귀({s['recursive']})"
    text = "|".join(s.get("type", [])) or ("조합" if "anyOf" in s else "?")
    if s.get("format"):
        text += f"({s['format']})"
    if s.get("nullable"):
        text += "|null"
    return text


def _extra_label(value: Any) -> str:
    if value is True:
        return "허용"
    if value is False:
        return "거부"
    return _label(value)


def diff_shape(spec: Shape, impl: Shape, where: str) -> list[str]:
    """두 모양의 차이를 위치와 함께 돌려준다. 타입이 다르면 그 아래는 보지 않는다."""
    type_text = f"{where}: 타입이 다르다 (명세 {_label(spec)}, 구현 {_label(impl)})"
    if spec.get("any") or impl.get("any"):
        return [] if spec == impl else [type_text]
    if (spec.get("type"), spec.get("format")) != (impl.get("type"), impl.get("format")):
        return [type_text]

    found: list[str] = []
    if bool(spec.get("nullable")) != bool(impl.get("nullable")):
        found.append(f"{where}: null 허용이 다르다 (명세 {_label(spec)}, 구현 {_label(impl)})")
    if spec.get("enum") != impl.get("enum"):
        found.append(
            f"{where}: enum 값이 다르다 (명세 {spec.get('enum')}, 구현 {impl.get('enum')})"
        )
    if spec.get("anyOf") != impl.get("anyOf"):
        found.append(f"{where}: anyOf/oneOf 조합이 다르다")

    if "properties" in spec or "properties" in impl:
        s_props, i_props = spec.get("properties", {}), impl.get("properties", {})
        found += [
            f"{where}.{n}: 필드가 명세에만 있다" for n in sorted(s_props.keys() - i_props.keys())
        ]
        found += [
            f"{where}.{n}: 필드가 구현에만 있다" for n in sorted(i_props.keys() - s_props.keys())
        ]
        s_req, i_req = set(spec.get("required", [])), set(impl.get("required", []))
        for name in sorted((s_req ^ i_req) & s_props.keys() & i_props.keys()):
            found.append(
                f"{where}.{name}: 필수 여부가 다르다 (명세 {'필수' if name in s_req else '선택'}, "
                f"구현 {'필수' if name in i_req else '선택'})"
            )
        for name in sorted(s_props.keys() & i_props.keys()):
            found += diff_shape(s_props[name], i_props[name], f"{where}.{name}")
        s_extra = spec.get("additionalProperties", True)
        i_extra = impl.get("additionalProperties", True)
        if isinstance(s_extra, dict) and isinstance(i_extra, dict):
            found += diff_shape(s_extra, i_extra, f"{where}.*")
        elif s_extra != i_extra:
            found.append(
                f"{where}: 정의되지 않은 필드 허용(additionalProperties)이 다르다 "
                f"(명세 {_extra_label(s_extra)}, 구현 {_extra_label(i_extra)})"
            )
    if "items" in spec or "items" in impl:
        found += diff_shape(spec.get("items", ANY), impl.get("items", ANY), f"{where}[]")
    return found


# ------------------------------------------------------------------ 엔드포인트


def _base_path(doc: Doc) -> str:
    servers = doc.get("servers") or []
    if not servers:
        return ""
    return urlsplit(servers[0].get("url", "")).path.rstrip("/")


def _operations(doc: Doc) -> dict[tuple[str, str], dict[str, Any]]:
    """(메서드, 정규화 경로) -> 작업. 경로 변수 이름은 요청 모양과 무관하므로 `{}`로 맞춘다."""
    base = _base_path(doc)
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for path, item in (doc.get("paths") or {}).items():
        item = _resolve(doc, item)
        full = base + path
        for method in HTTP_METHODS:
            if method in item:
                op = dict(item[method])
                op["parameters"] = _merge_parameters(
                    doc, item.get("parameters", []), op.get("parameters", [])
                )
                op["_path"] = full
                found[(method.upper(), re.sub(r"\{[^}]+\}", "{}", full))] = op
    return found


def _merge_parameters(doc: Doc, shared: list[Any], own: list[Any]) -> list[dict[str, Any]]:
    """path 수준 파라미터에 작업 수준을 덮어쓴다. (in, name)이 같으면 작업 쪽이 이긴다."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in [*shared, *own]:
        p = _resolve(doc, raw)
        merged[(p["in"], p["name"])] = p
    return list(merged.values())


def _parameters(doc: Doc, op: dict[str, Any]) -> dict[tuple[str, str], tuple[bool, Shape]]:
    path_vars = re.findall(r"\{([^}]+)\}", op["_path"])
    params: dict[tuple[str, str], tuple[bool, Shape]] = {}
    for p in op["parameters"]:
        where, name = p["in"], p["name"]
        if where == "path":
            name = f"#{path_vars.index(name) + 1}" if name in path_vars else name
        elif where == "header":
            name = name.lower()
        params[(where, name)] = (
            bool(p.get("required", where == "path")),
            shape(doc, p.get("schema")),
        )
    return params


def _content(doc: Doc, node: dict[str, Any]) -> dict[str, Shape]:
    return {
        media: shape(doc, (body or {}).get("schema"))
        for media, body in (node.get("content") or {}).items()
    }


def _security(doc: Doc, op: dict[str, Any]) -> set[frozenset[tuple[tuple[str, Any], ...]]]:
    schemes = (doc.get("components") or {}).get("securitySchemes", {})
    result = set()
    for requirement in op.get("security", doc.get("security", [])):
        entry = []
        for name in requirement:
            scheme = _resolve(doc, schemes.get(name, {}))
            # 쿠키·헤더 이름은 대소문자를 그대로 비교하고 나머지는 소문자로 맞춘다.
            entry.append(
                tuple(
                    (k, scheme[k] if k == "name" else str(scheme[k]).lower())
                    for k in SECURITY_FIELDS
                    if k in scheme
                )
            )
        result.add(frozenset(entry))
    return result


def _security_label(value: set[frozenset[tuple[tuple[str, Any], ...]]]) -> str:
    if not value:
        return "인증 없음"
    texts = []
    for entry in sorted(value, key=str):
        if not entry:
            texts.append("{}(인증 없이도 허용)")
        else:
            texts.append("+".join("/".join(str(v) for _, v in s) for s in sorted(entry)))
    return ", ".join(texts)


def _default_422_hint(node: Any, code: str) -> str:
    if code != "422" or "HTTPValidationError" not in json.dumps(node):
        return ""
    return (
        " FastAPI 기본 422(HTTPValidationError)가 남아 있다. "
        "라우트의 responses에 명세 모양(Error)의 422를 선언한다"
    )


def _compare_content(spec: dict[str, Shape], impl: dict[str, Shape], where: str) -> list[str]:
    found = []
    if spec.keys() != impl.keys():
        found.append(
            f"{where}: content-type이 다르다 (명세 {sorted(spec) or '본문 없음'}, "
            f"구현 {sorted(impl) or '본문 없음'})"
        )
    for media in sorted(spec.keys() & impl.keys()):
        found += diff_shape(spec[media], impl[media], f"{where} {media} 본문")
    return found


def _compare_operation(spec: Doc, s_op: dict, impl: Doc, i_op: dict, label: str) -> list[str]:
    found: list[str] = []

    s_params, i_params = _parameters(spec, s_op), _parameters(impl, i_op)
    found += [
        f"{label} 파라미터 {k[0]} {k[1]}: 명세에만 있다"
        for k in sorted(s_params.keys() - i_params.keys())
    ]
    found += [
        f"{label} 파라미터 {k[0]} {k[1]}: 구현에만 있다"
        for k in sorted(i_params.keys() - s_params.keys())
    ]
    for key in sorted(s_params.keys() & i_params.keys()):
        (s_req, s_shape), (i_req, i_shape) = s_params[key], i_params[key]
        where = f"{label} 파라미터 {key[0]} {key[1]}"
        if s_req != i_req:
            found.append(f"{where}: 필수 여부가 다르다 (명세 {s_req}, 구현 {i_req})")
        found += diff_shape(s_shape, i_shape, where)

    s_body, i_body = s_op.get("requestBody"), i_op.get("requestBody")
    if (s_body is None) != (i_body is None):
        found.append(
            f"{label}: 요청 본문 유무가 다르다 (명세 {'있음' if s_body else '없음'}, "
            f"구현 {'있음' if i_body else '없음'})"
        )
    elif s_body is not None:
        s_body, i_body = _resolve(spec, s_body), _resolve(impl, i_body)
        if bool(s_body.get("required")) != bool(i_body.get("required")):
            found.append(f"{label}: 요청 본문 필수 여부가 다르다")
        found += _compare_content(
            _content(spec, s_body), _content(impl, i_body), f"{label} 요청 본문"
        )

    s_resp = {str(c): v for c, v in (s_op.get("responses") or {}).items()}
    i_resp = {str(c): v for c, v in (i_op.get("responses") or {}).items()}
    for code in sorted(s_resp.keys() - i_resp.keys()):
        found.append(f"{label} 응답 {code}: 명세에만 있다")
    for code in sorted(i_resp.keys() - s_resp.keys()):
        found.append(f"{label} 응답 {code}: 구현에만 있다.{_default_422_hint(i_resp[code], code)}")
    for code in sorted(s_resp.keys() & i_resp.keys()):
        s_node, i_node = _resolve(spec, s_resp[code]), _resolve(impl, i_resp[code])
        diffs = _compare_content(
            _content(spec, s_node), _content(impl, i_node), f"{label} 응답 {code}"
        )
        hint = _default_422_hint(i_node, code)
        if diffs and hint:
            diffs.insert(0, f"{label} 응답 422:{hint}")
        found += diffs

    s_sec, i_sec = _security(spec, s_op), _security(impl, i_op)
    if s_sec != i_sec:
        found.append(
            f"{label}: security가 다르다 (명세 {_security_label(s_sec)}, 구현 {_security_label(i_sec)})"
        )
    return found


def compare(spec: Doc, impl: Doc, *, strict: bool = False) -> Report:
    report = Report()
    spec_ops, impl_ops = _operations(spec), _operations(impl)

    for key in sorted(impl_ops.keys() - spec_ops.keys()):
        report.errors.append(
            f"{key[0]} {impl_ops[key]['_path']}: 구현에만 있다(openapi.yaml에 없음)"
        )
    for key in sorted(spec_ops.keys() - impl_ops.keys()):
        message = f"{key[0]} {spec_ops[key]['_path']}: 명세에만 있다(아직 구현 안 됨)"
        (report.errors if strict else report.warnings).append(message)

    for key in sorted(spec_ops.keys() & impl_ops.keys()):
        report.checked += 1
        label = f"{key[0]} {spec_ops[key]['_path']}"
        report.errors += _compare_operation(spec, spec_ops[key], impl, impl_ops[key], label)
    return report


# ------------------------------------------------------------------ 실행


def _load_impl() -> Doc:
    from game_cat_api.main import app

    return app.openapi()


def _summary(lines: list[str]) -> None:
    print("\n".join(lines))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def run(spec_path: Path, impl: Doc | None = None, *, strict: bool = False) -> int:
    lines = ["### openapi.yaml 대조", ""]
    if not spec_path.exists():
        lines.append(f"- `{spec_path.name}`이 아직 없다. 대조를 건너뛴다.")
        _summary(lines)
        return 1 if strict else 0

    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    try:
        validate(spec)
    except Exception as exc:  # 검증기는 여러 종류의 예외를 낸다
        lines.append(f"- 실패: `{spec_path.name}`이 OpenAPI 형식에 맞지 않다: {exc}")
        _summary(lines)
        return 1

    impl = _load_impl() if impl is None else impl
    try:
        validate(impl)
    except Exception as exc:
        lines.append(f"- 실패: 구현 문서(FastAPI)가 OpenAPI 형식에 맞지 않다: {exc}")
        _summary(lines)
        return 1

    report = compare(spec, impl, strict=strict)
    lines.append(f"- 모드: {'strict(미구현 API도 실패)' if strict else '기본(미구현 API는 경고)'}")
    lines.append(f"- 양쪽에 있어 비교한 엔드포인트: {report.checked}개")
    lines += [f"- 실패: {e}" for e in report.errors]
    lines += [f"- 경고: {w}" for w in report.warnings]
    lines.append(f"- 결과: {'실패' if report.errors else '통과'}")
    _summary(lines)
    return 1 if report.errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC)
    parser.add_argument(
        "--strict",
        action="store_true",
        default=os.environ.get("OPENAPI_STRICT", "").lower() in {"1", "true"},
    )
    args = parser.parse_args(argv)
    return run(args.spec, strict=args.strict)


if __name__ == "__main__":
    sys.exit(main())
