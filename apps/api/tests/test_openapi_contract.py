"""코드가 만든 API 문서를 openapi.yaml과 더 자세히 맞춰 본다.

scripts/check_openapi.py(CI)는 경로·파라미터·본문 유무·응답 코드를 본다. 여기서는 그 밖에
보안 대안(security), 응답 헤더(Set-Cookie, Retry-After), 오류 응답이 Error 스키마인지, servers를 본다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from game_cat_api.main import app
from scripts.check_openapi import compare

SPEC_PATH = Path(__file__).resolve().parents[3] / "openapi.yaml"
if not SPEC_PATH.exists():
    # compose의 api-test 컨테이너에는 apps/api만 들어간다. 같은 검사는 CI api job에서 돈다.
    pytest.skip("저장소 루트의 openapi.yaml이 없어 건너뜀", allow_module_level=True)
SPEC = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
IMPL = app.openapi()


def _resolve(doc, node):
    while isinstance(node, dict) and "$ref" in node:
        target = doc
        for part in node["$ref"][2:].split("/"):
            target = target[part]
        node = target
    return node


def _operations(doc):
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if method in {"get", "post", "put", "delete", "patch"}:
                yield (method, path), op


def _normalize(alternatives):
    return sorted(sorted(a) for a in alternatives)


SPEC_OPS = dict(_operations(SPEC))
IMPL_OPS = dict(_operations(IMPL))


def test_strict_contract_passes_with_all_16_operations():
    report = compare(SPEC, IMPL, strict=True)
    assert report.errors == [] and report.warnings == []
    assert report.checked == 16


def test_servers_prefix():
    assert IMPL["servers"] == [{"url": "/api/v1"}]


@pytest.mark.parametrize("key", sorted(SPEC_OPS))
def test_security_alternatives_match(key):
    spec_security = SPEC_OPS[key].get("security", SPEC.get("security"))
    impl_security = IMPL_OPS[key].get("security")
    assert _normalize(impl_security) == _normalize(spec_security)


@pytest.mark.parametrize("key", sorted(SPEC_OPS))
def test_response_headers_and_error_schema(key):
    for code, spec_response in SPEC_OPS[key]["responses"].items():
        spec_response = _resolve(SPEC, spec_response)
        impl_response = IMPL_OPS[key]["responses"][code]
        assert set(spec_response.get("headers", {})) == set(impl_response.get("headers", {})), code
        spec_schema = spec_response.get("content", {}).get("application/json", {}).get("schema")
        if spec_schema == {"$ref": "#/components/schemas/Error"}:
            impl_schema = impl_response["content"]["application/json"]["schema"]
            assert impl_schema == {"$ref": "#/components/schemas/Error"}, code


def test_security_schemes_match():
    assert (
        IMPL["components"]["securitySchemes"].keys() == SPEC["components"]["securitySchemes"].keys()
    )
    for name, scheme in SPEC["components"]["securitySchemes"].items():
        impl = IMPL["components"]["securitySchemes"][name]
        assert (impl["type"], impl["in"], impl["name"]) == (
            scheme["type"],
            scheme["in"],
            scheme["name"],
        )
