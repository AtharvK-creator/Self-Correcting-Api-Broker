"""Authenticated catalog imports in the disposable PG stack."""
import asyncio
import json
import uuid

import pytest
from sqlalchemy import func, select, text

from app.failures.patterns import record
from app.models.application import ApiSpecImport
from app.models.graph import GraphEdge, GraphNode
from app.models.recovery import AuditEvent
from app.models.registry import Api, ApiEndpoint, ApiParameter, ApiVersion
from app.registry.safe_spec import MASK, MAX_BYTES
from tests_integration.test_patterns import pytestmark, sample, sessions
from tests_integration.test_phase3 import account, client, headers, scopes

BASE = "integrations/import/"
SPEC = b"""
openapi: 3.1.0
info: {title: Billing, version: '1.0'}
servers: [{url: 'https://billing.example.org/v1'}]
security: [{BearerAuth: []}]
components:
  securitySchemes:
    BearerAuth: {type: http, scheme: bearer}
  schemas:
    Order:
      type: object
      properties: {quantity: {type: integer}, api_key: {type: string, example: NEVER_STORE}}
paths:
  /orders/{orderId}:
    parameters: [{name: orderId, in: path, required: true, schema: {type: integer}}]
    get:
      summary: Read order
      parameters: [{name: Authorization, in: header, example: 'Bearer NEVER_STORE'}]
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Order'}
    post:
      requestBody:
        content: {application/json: {schema: {$ref: '#/components/schemas/Order'}}}
      responses: {'201': {description: Created}}
"""
COLLECTION = {
    "info":{"name":"Warehouse","schema":"https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "variable":[{"key":"baseUrl","value":"https://warehouse.example.org/v1"}],
    "auth":{"type":"bearer","bearer":[{"key":"token","value":"NEVER_STORE"}]},
    "event":[{"script":{"exec":["NEVER_STORE"]}}],
    "item":[{"name":"Products","item":[{"name":"Update","request":{
        "method":"PATCH", "url":"{{baseUrl}}/products/:id?api_key=NEVER_STORE",
        "header":[{"key":"Authorization","value":"Bearer NEVER_STORE"}],
        "body":{"mode":"raw","raw":'{"title":"NEVER_STORE","active":true}'}}}]}]
}


async def login(client, sessions, scope, role="DEVELOPER"):
    user = account(scope, role)
    async with sessions.begin() as db:
        db.add(user)
    client.headers.update(headers(user))
    return user


async def send(client, data=SPEC, kind="openapi", **fields):
    return await client.post(BASE+kind, files={"file":("NEVER_STORE.yaml", data)}, data=fields)


async def test_preview_commit_audit_and_broker_link(client, sessions, scopes, monkeypatch):
    user = await login(client, sessions, scopes[0])
    def forbidden(*a, **k):
        pytest.fail("Import attempted network access")
    monkeypatch.setattr("socket.getaddrinfo", forbidden)
    monkeypatch.setattr("app.api.v1.broker.execute_upstream", forbidden)
    preview = await send(client, dry_run="true")
    assert preview.status_code == 200, preview.text
    assert preview.json()["status"] == "PREVIEW" and MASK in preview.text
    assert "NEVER_STORE" not in preview.text
    assert (await client.get("apis")).json() == []
    assert (await client.get("integrations/imports")).json() == []
    result = await send(client, **{k:str(v) for k,v in scopes[0].items()})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["endpoints_discovered"] == 2 and data["schemas_parsed"] == 1
    api_id = uuid.UUID(data["apis"][0]["api_id"])
    history = (await client.get("integrations/imports")).json()
    assert history[0]["actor_id"] == str(user.id)
    path = "integrations/imports/" + data["import_id"]
    detail = await client.get(path)
    assert "NEVER_STORE" not in detail.text
    op = detail.json()["catalog"]["apis"][0]["operations"]
    assert op[0]["schema"]["responses"]["200"]["application/json"]["$ref"].endswith("Order")
    assert op[1]["schema"]["request"]["application/json"]["$ref"].endswith("Order")
    assert (await client.get("graph/overview")).json()["total_endpoints"] == 2
    assert (await send(client)).status_code == 409
    assert len((await client.get("apis")).json()) == 1
    async with sessions() as db:
        for model, count in [(Api,1),(GraphNode,4),(GraphEdge,3),(ApiSpecImport,2),(AuditEvent,2)]:
            assert await db.scalar(select(func.count()).select_from(model).filter_by(**scopes[0])) == count
        for model in (ApiParameter,ApiVersion):
            assert await db.scalar(select(func.count()).select_from(model).where(
                model.endpoint_id.in_(select(ApiEndpoint.id).filter_by(api_id=api_id)))) == (3 if model == ApiParameter else 2)
        for table in ("api_spec_imports","api_versions","api_parameters","apis","api_endpoints","audit_events","graph_nodes"):
            assert not await db.scalar(text(f"SELECT EXISTS(SELECT FROM {table} x WHERE to_jsonb(x)::text LIKE '%NEVER_STORE%')"))
        req, failure = sample(api_id)
        saved = await db.run_sync(record, req, scopes[0], failure)
        assert saved.failure_pattern.endpoint_id == uuid.UUID(op[0]["endpoint_id"])
    for scope in scopes[1:]:
        await login(client, sessions, scope)
        assert (await client.get(path)).status_code == 404
        assert (await client.get("integrations/imports")).json() == []


async def test_postman_and_concurrent_duplicate(client, sessions, scopes):
    await login(client, sessions, scopes[0])
    async def upload():
        return await send(client, json.dumps(COLLECTION), "postman")
    results = await asyncio.gather(upload(), upload())
    assert sorted(r.status_code for r in results) == [200,409]
    item = next(r.json() for r in results if r.status_code == 200)
    detail = await client.get("integrations/imports/"+item["import_id"])
    assert "NEVER_STORE" not in detail.text and MASK in detail.text
    op = detail.json()["catalog"]["apis"][0]["operations"][0]
    assert op["path"] == "/v1/products/{id}" and op["schema"]["folders"] == ["Products"]
    assert op["schema"]["authentication"] == "bearer"
    assert op["schema"]["request"]["properties"]["active"] == {"type":"boolean"}
    assert {p["location"] for p in op["parameters"]} == {"header","path","query"}


async def test_access_failures_and_limits(client, sessions, scopes):
    assert (await send(client)).status_code == 401
    for role in ("VIEWER","REVIEWER"):
        await login(client, sessions, scopes[0], role)
        assert (await send(client)).status_code == 403
    await login(client, sessions, scopes[0], "ADMIN")
    assert (await send(client, **{k:str(v) for k,v in scopes[1].items()})).status_code == 404
    for size in (MAX_BYTES+1, MAX_BYTES+70000):
        assert (await send(client, b"x"*size)).status_code == 413
    cyclic = SPEC.replace(b"quantity: {type: integer}", b"quantity: {$ref: '#/components/schemas/Order'}")
    result = await asyncio.wait_for(send(client, cyclic), 3)
    assert result.status_code == 422
    assert result.json()["detail"] == {"code":"circular_reference",
                                       "path":"#/components/schemas/Order/properties/quantity/$ref"}
    assert (await client.get("apis")).json() == []
    logs = (await client.get("integrations/imports")).json()
    assert logs[0]["status"] == "FAILED" and "NEVER_STORE" not in str(logs)


async def test_rls_catalog_children(client, sessions, scopes):
    from app.auth.scope import _apply_scope
    from sqlalchemy.exc import DBAPIError
    await login(client, sessions, scopes[0])
    result = await send(client)
    api_id = uuid.UUID(result.json()["apis"][0]["api_id"])
    async with sessions() as db:
        endpoint = await db.scalar(select(ApiEndpoint.id).filter_by(api_id=api_id))
        db.info["scope"] = scopes[1]
        await db.run_sync(lambda s: _apply_scope(s, s.get_transaction(), s.connection()))
        for model in (ApiVersion, ApiParameter):
            assert not await db.scalar(select(model.id).filter_by(endpoint_id=endpoint))
            with pytest.raises(DBAPIError) as caught:
                async with db.begin_nested():
                    values = dict(version_string="1") if model == ApiVersion else dict(
                        name="a", location="query", data_type="string")
                    db.add(model(endpoint_id=endpoint, **values))
                    await db.flush()
            assert caught.value.orig.sqlstate == "42501"
