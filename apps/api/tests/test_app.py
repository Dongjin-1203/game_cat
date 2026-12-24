"""앱이 뜨고 OpenAPI 문서를 만드는지 확인한다."""

from __future__ import annotations

from fastapi.testclient import TestClient
from openapi_spec_validator import validate

from game_cat_api import main


def test_openapi_document_is_valid(monkeypatch):
    """FastAPI가 만드는 API 문서가 OpenAPI 형식으로 유효해야 openapi.yaml과 대조할 수 있다."""
    # 필수 설정이 없으면 어떤 요청도 처리하지 않는다(test_required_settings.py). 여기서는 문서만 본다.
    monkeypatch.setattr("game_cat_api.settings_check.check_required_settings", lambda _: None)
    response = TestClient(main.app).get("/openapi.json")

    assert response.status_code == 200
    validate(response.json())
