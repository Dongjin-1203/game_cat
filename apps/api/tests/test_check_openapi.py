"""openapi.yaml 대조 스크립트가 어긋남을 잡고, 일치하면 통과하는지 합성 명세·합성 앱으로 확인한다."""

from __future__ import annotations

import copy

import pytest
import yaml

from scripts.check_openapi import DEFAULT_SPEC, compare, diff_shape, main, run, shape
from tests.fixtures.contract_app import BROKEN_CASES, build_app


def _doc(paths, **extra):
    return {"openapi": "3.1.0", "info": {"title": "t", "version": "1"}, "paths": paths, **extra}


MATCH = {
    "get": {
        "parameters": [
            {"name": "match_id", "in": "path", "required": True, "schema": {"type": "string"}}
        ],
        "responses": {"200": {"description": "ok"}},
    }
}


def test_same_operations_pass_even_if_path_variable_names_differ():
    spec_item = copy.deepcopy(MATCH)
    spec_item["get"]["parameters"][0]["name"] = "matchId"
    spec = _doc({"/matches/{matchId}": spec_item})
    impl = _doc({"/matches/{match_id}": copy.deepcopy(MATCH)})

    report = compare(spec, impl)

    assert report.errors == []
    assert report.checked == 1


def test_operation_only_in_implementation_fails():
    report = compare(_doc({}), _doc({"/matches/{match_id}": MATCH}))

    assert report.errors == ["GET /matches/{match_id}: 구현에만 있다(openapi.yaml에 없음)"]


@pytest.mark.parametrize(("strict", "fails"), [(False, False), (True, True)])
def test_operation_only_in_spec_fails_only_in_strict_mode(strict, fails):
    report = compare(_doc({"/matches/{id}": MATCH}), _doc({}), strict=strict)

    assert bool(report.errors) is fails


def test_different_response_codes_fail():
    impl_op = copy.deepcopy(MATCH)
    impl_op["get"]["responses"] = {"201": {"description": "created"}}

    report = compare(_doc({"/matches/{id}": MATCH}), _doc({"/matches/{id}": impl_op}))

    assert report.errors == [
        "GET /matches/{id} 응답 200: 명세에만 있다",
        "GET /matches/{id} 응답 201: 구현에만 있다.",
    ]


def test_422_not_in_spec_fails():
    """1단계와 달리 FastAPI가 붙이는 422도 명세에 없으면 실패다(명세는 422 본문을 Error로 정한다)."""
    impl_op = copy.deepcopy(MATCH)
    impl_op["get"]["responses"]["422"] = {"description": "Validation Error"}

    report = compare(_doc({"/matches/{id}": MATCH}), _doc({"/matches/{id}": impl_op}))

    assert report.errors == ["GET /matches/{id} 응답 422: 구현에만 있다."]


def test_missing_query_parameter_fails():
    impl_op = copy.deepcopy(MATCH)
    impl_op["get"]["parameters"].append(
        {"name": "date", "in": "query", "required": True, "schema": {"type": "string"}}
    )

    report = compare(_doc({"/matches/{id}": MATCH}), _doc({"/matches/{id}": impl_op}))

    assert report.errors == ["GET /matches/{id} 파라미터 query date: 구현에만 있다"]


def test_missing_spec_file_is_skipped_unless_strict(tmp_path):
    missing = tmp_path / "openapi.yaml"

    assert main(["--spec", str(missing)]) == 0
    assert main(["--spec", str(missing), "--strict"]) == 1


def test_invalid_spec_file_fails(tmp_path):
    spec = tmp_path / "openapi.yaml"
    spec.write_text("openapi: 3.1.0\npaths: {}\n", encoding="utf-8")  # info가 없다

    assert main(["--spec", str(spec)]) == 1


def test_valid_spec_matching_implementation_passes(tmp_path):
    # 구현이 만든 문서를 그대로 명세로 쓰면 항상 일치해야 한다(라우트가 생긴 뒤에도 성립).
    from game_cat_api.main import app

    spec = tmp_path / "openapi.yaml"
    spec.write_text(yaml.safe_dump(app.openapi(), allow_unicode=True), encoding="utf-8")

    assert main(["--spec", str(spec)]) == 0


def test_operation_parameter_overrides_path_parameter():
    """OpenAPI에서 허용하는 덮어쓰기: 같은 (in, name)을 operation에서 다시 정의하면 그쪽을 쓴다."""
    shared = {"name": "limit", "in": "query", "required": True, "schema": {"type": "integer"}}
    own = {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer"}}
    spec_item = copy.deepcopy(MATCH)
    spec_item["parameters"] = [shared]
    spec_item["get"]["parameters"].append(own)
    impl_item = copy.deepcopy(MATCH)
    impl_item["get"]["parameters"].append(own)

    report = compare(_doc({"/matches/{id}": spec_item}), _doc({"/matches/{id}": impl_item}))

    assert report.errors == []


# ------------------------------------------------ 스키마 모양 비교


def _diff(spec_schema, impl_schema, spec_doc=None, impl_doc=None):
    spec_doc, impl_doc = spec_doc or {}, impl_doc or {}
    return diff_shape(shape(spec_doc, spec_schema), shape(impl_doc, impl_schema), "본문")


def test_null_notation_and_ref_names_do_not_matter():
    """`type: [x, 'null']`와 pydantic의 `anyOf: [x, null]`, 서로 다른 스키마 이름은 같은 모양이다."""
    spec_doc = {
        "components": {
            "schemas": {
                "User": {
                    "type": "object",
                    "required": ["nickname"],
                    "properties": {"nickname": {"type": ["string", "null"]}},
                }
            }
        }
    }
    impl_doc = {
        "components": {
            "schemas": {
                "UserOut": {
                    "type": "object",
                    "required": ["nickname"],
                    "properties": {"nickname": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
                }
            }
        }
    }

    found = _diff(
        {"$ref": "#/components/schemas/User"},
        {"$ref": "#/components/schemas/UserOut"},
        spec_doc,
        impl_doc,
    )

    assert found == []


@pytest.mark.parametrize(
    ("spec_schema", "impl_schema", "expected"),
    [
        (
            {"type": "number"},
            {"type": "integer"},
            "본문: 타입이 다르다 (명세 number, 구현 integer)",
        ),
        (
            {"type": "string", "format": "date-time"},
            {"type": "string"},
            "본문: 타입이 다르다 (명세 string(date-time), 구현 string)",
        ),
        ({"type": ["integer", "null"]}, {"type": "integer"}, "본문: null 허용이 다르다"),
        ({"enum": ["a", "b"]}, {"enum": ["a"]}, "본문: enum 값이 다르다"),
        (
            {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
            {"type": "object", "properties": {"a": {"type": "string"}}},
            "본문.a: 필수 여부가 다르다 (명세 필수, 구현 선택)",
        ),
        (
            {"type": "object", "additionalProperties": False},
            {"type": "object"},
            "본문: 정의되지 않은 필드 허용(additionalProperties)이 다르다 (명세 거부, 구현 허용)",
        ),
        (
            {"type": "array", "items": {"type": "integer"}},
            {"type": "array", "items": {"type": "string"}},
            "본문[]: 타입이 다르다",
        ),
    ],
)
def test_schema_differences_are_reported(spec_schema, impl_schema, expected):
    found = _diff(spec_schema, impl_schema)

    assert len(found) == 1
    assert found[0].startswith(expected)


def test_value_constraints_and_descriptions_are_ignored():
    found = _diff(
        {"type": "string", "maxLength": 64, "pattern": "^a$", "description": "명세"},
        {"type": "string", "title": "Nickname"},
    )

    assert found == []


def test_security_compares_scheme_definition_not_name():
    cookie = {"type": "apiKey", "in": "cookie", "name": "__Host-gc_session"}
    spec_op = copy.deepcopy(MATCH)
    spec_op["get"]["security"] = [{"sessionCookie": []}]
    impl_op = copy.deepcopy(MATCH)
    impl_op["get"]["security"] = [{"APIKeyCookie": []}]
    spec = _doc({"/m/{id}": spec_op}, components={"securitySchemes": {"sessionCookie": cookie}})
    impl = _doc({"/m/{id}": impl_op}, components={"securitySchemes": {"APIKeyCookie": cookie}})
    renamed = copy.deepcopy(impl)
    renamed["components"]["securitySchemes"]["APIKeyCookie"]["name"] = "session"

    assert compare(spec, impl).errors == []
    assert compare(spec, renamed).errors[0].startswith("GET /m/{id}: security가 다르다")


def test_servers_prefix_is_part_of_the_path():
    """명세는 `servers: /api/v1` + `/me`, 구현은 `/api/v1/me`로 써도 같은 엔드포인트다."""
    spec = _doc({"/matches/{id}": MATCH}, servers=[{"url": "/api/v1"}])
    impl = _doc({"/api/v1/matches/{id}": MATCH})

    report = compare(spec, impl)

    assert (report.errors, report.checked) == ([], 1)


# ------------------------------------------------ 실제 openapi.yaml + 합성 FastAPI 앱


@pytest.fixture(scope="module")
def real_spec():
    if not DEFAULT_SPEC.exists():
        pytest.skip("openapi.yaml이 없다(컨테이너에서는 OPENAPI_SPEC으로 준다)")
    return yaml.safe_load(DEFAULT_SPEC.read_text(encoding="utf-8"))


def test_contract_app_matching_spec_passes(real_spec):
    report = compare(real_spec, build_app().openapi())

    assert report.errors == []
    assert report.checked == 3  # GET /me, PUT /me/nickname, GET /games/{game_id}/opponents


EXPECTED_ERRORS = {
    "extra_field": "GET /api/v1/me 응답 200 application/json 본문.email: 필드가 구현에만 있다",
    "not_nullable": "GET /api/v1/me 응답 200 application/json 본문.nickname: null 허용이 다르다",
    "int_type": "본문.items[].model.temperature: 타입이 다르다 (명세 number, 구현 integer)",
    "enum_value": "본문.items[].difficulty: enum 값이 다르다",
    "param_type": "파라미터 path #1: 타입이 다르다 (명세 string, 구현 integer)",
    "extra_param": "GET /api/v1/games/{game_id}/opponents 파라미터 query limit: 구현에만 있다",
    "no_security": "GET /api/v1/me: security가 다르다",
    "content_type": "응답 200: content-type이 다르다 (명세 ['application/json'], 구현 ['text/plain'])",
    "allow_extra": "PUT /api/v1/me/nickname 요청 본문 application/json 본문: 정의되지 않은 필드 허용",
    "default_422": "PUT /api/v1/me/nickname 응답 422: FastAPI 기본 422(HTTPValidationError)",
    "extra_route": "GET /api/v1/admin/stats: 구현에만 있다(openapi.yaml에 없음)",
}


def test_every_broken_case_has_an_expectation():
    assert set(EXPECTED_ERRORS) == set(BROKEN_CASES)


@pytest.mark.parametrize("broken", BROKEN_CASES)
def test_contract_app_with_one_difference_fails(real_spec, broken):
    errors = compare(real_spec, build_app(broken).openapi()).errors

    assert any(EXPECTED_ERRORS[broken] in e for e in errors), errors


def test_run_with_real_spec_and_contract_app(real_spec):
    """검사기 전체 흐름(명세·구현 형식 검증 포함). 3개만 구현했으므로 기본 모드는 통과, strict는 실패."""
    impl = build_app().openapi()

    assert run(DEFAULT_SPEC, impl) == 0
    assert run(DEFAULT_SPEC, impl, strict=True) == 1
    assert run(DEFAULT_SPEC, build_app("int_type").openapi()) == 1
