"""앱이 뜨고 OpenAPI 문서를 만드는지 확인한다."""

from __future__ import annotations

from fastapi.testclient import TestClient
from openapi_spec_validator import validate

from game_cat_api.main import app


def test_openapi_document_is_valid():
    """FastAPI가 만드는 API 문서가 OpenAPI 형식으로 유효해야 openapi.yaml과 대조할 수 있다."""
    response = TestClient(app).get("/openapi.json")

    assert response.status_code == 200
    validate(response.json())
