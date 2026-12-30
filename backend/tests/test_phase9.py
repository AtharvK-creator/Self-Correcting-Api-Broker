import uuid
from unittest.mock import patch

import httpx
import pytest
from pydantic import ValidationError

from app.api.v1.broker import BrokerExecuteRequest
from app.broker.upstream import SSRFError, UpstreamExecutionError, execute_upstream
from app.config import Settings, get_settings


def production(**overrides):
    config = dict(app_env="production", secret_key=uuid.uuid4().hex + uuid.uuid4().hex,
                  database_url="postgresql+asyncpg://broker@db/service", database_url_sync="postgresql://broker@db/service",
                  upstream_allowed_hosts="orders.example.org", cors_allow_origins="https://console.example.org")
    return Settings(_env_file=None, **{**config, **overrides})


@pytest.mark.parametrize("config", [
    {"secret_key": "change-me-use-a-real-secret-key-at-least-32-chars"},
    {"database_url": "postgresql+asyncpg://broker:changeme@db/db"},
    {"upstream_verify_tls": False}, {"upstream_allowed_hosts": ""},
    {"cors_allow_origins": "*"}, {"cors_allow_origins": "http://localhost:3000"},
])
def test_production_startup_guards(config):
    assert production().app_env == "production"
    with pytest.raises(ValidationError):
        production(**config)


@pytest.mark.parametrize("path", ["//other.org", "/../orders", "/orders?token=hidden", "/%2e%2e/orders"])
def test_path_validation(path):
    with pytest.raises(ValidationError):
        BrokerExecuteRequest(api_id=uuid.uuid4(), endpoint_path=path)


async def test_bounded_pinned_transport(monkeypatch):
    calls = []
    async def handle(self, request):
        calls.append(request)
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == request.extensions["sni_hostname"] == "orders.example.org"
        if request.url.path == "/large":
            return httpx.Response(200, content=b"a" * 1025)
        return httpx.Response(307, headers={"Location": "https://other.example.org/redirect"})
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setattr(get_settings(), "upstream_max_bytes", 1024)
    args = dict(correlation_id=uuid.uuid4(), headers={"Host": "wrong.example.org"},
                registered_host="orders.example.org")
    with patch("socket.getaddrinfo", return_value=[(None, None, None, None, ("93.184.216.34", 0))]):
        with pytest.raises(UpstreamExecutionError):
            await execute_upstream(method="GET", url="https://orders.example.org/large", **args)
        with pytest.raises(SSRFError):
            await execute_upstream(method="GET", url="https://orders.example.org/orders", **args)
        response = await execute_upstream(method="POST", url="https://orders.example.org/orders", **args)
        assert response.status_code == 307 and not response.is_success
    assert len(calls) == 3
