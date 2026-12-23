"""openapi.yaml 대조 스크립트가 차이를 실제로 잡는지 가상 명세(합성 데이터)로 확인한다."""

from __future__ import annotations

import copy

import pytest
import yaml

from scripts.check_openapi import compare, main


def _doc(paths):
    return {"openapi": "3.1.0", "info": {"title": "t", "version": "1"}, "paths": paths}


MATCH = {
    "get": {
        "parameters": [
            {"name": "match_id", "in": "path", "required": True, "schema": {"type": "string"}}
        ],
        "responses": {"200": {"description": "ok"}},
    }
}


def test_same_operations_pass_even_if_path_variable_names_differ():
    spec = _doc({"/matches/{matchId}": copy.deepcopy(MATCH)})
    impl = _doc({"/matches/{match_id}": copy.deepcopy(MATCH)})

    report = compare(spec, impl)

    assert report.errors == []
    assert report.checked == 1


def test_operation_only_in_implementation_fails():
    report = compare(_doc({}), _doc({"/matches/{match_id}": MATCH}))

    assert report.errors == ["GET /matches/{}: 구현에만 있다(openapi.yaml에 없음)"]


@pytest.mark.parametrize(("strict", "fails"), [(False, False), (True, True)])
def test_operation_only_in_spec_fails_only_in_strict_mode(strict, fails):
    report = compare(_doc({"/matches/{id}": MATCH}), _doc({}), strict=strict)

    assert bool(report.errors) is fails


def test_different_response_codes_fail():
    impl_op = copy.deepcopy(MATCH)
    impl_op["get"]["responses"] = {"201": {"description": "created"}}

    report = compare(_doc({"/matches/{id}": MATCH}), _doc({"/matches/{id}": impl_op}))

    assert len(report.errors) == 1
    assert "응답 코드" in report.errors[0]


def test_auto_422_only_warns():
    impl_op = copy.deepcopy(MATCH)
    impl_op["get"]["responses"]["422"] = {"description": "Validation Error"}

    report = compare(_doc({"/matches/{id}": MATCH}), _doc({"/matches/{id}": impl_op}))

    assert report.errors == []
    assert report.warnings


def test_missing_query_parameter_fails():
    impl_op = copy.deepcopy(MATCH)
    impl_op["get"]["parameters"].append(
        {"name": "date", "in": "query", "required": True, "schema": {"type": "string"}}
    )

    report = compare(_doc({"/matches/{id}": MATCH}), _doc({"/matches/{id}": impl_op}))

    assert "파라미터" in report.errors[0]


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
