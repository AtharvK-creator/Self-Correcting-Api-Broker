"""Import a running orders service and verify real HTTP requests through recovery."""
import asyncio
import socket
import uuid

import httpx
import pytest_asyncio
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.models.events import RequestEvent
from app.models.recovery import Policy
from app.models.registry import ApiEndpoint
from tests_integration.test_patterns import pytestmark, sessions
from tests_integration.test_phase3 import account, client, headers, scopes


@pytest_asyncio.fixture
async def orders(monkeypatch):
    """Loopback-only test transport. Neither the classifier nor upstream results are mocked."""
    service = FastAPI(title="Phase Seven Orders", version="1.0",
                      servers=[{"url": "http://orders.example.org"}])
    saved, calls = {}, []

    @service.put("/orders/{order_id}")
    async def put(order_id: int, payload: dict, request: Request):
        calls.append((order_id, payload, request.headers["x-correlation-id"]))
        if set(payload) != {"customer_id"}:
            return JSONResponse({"error": "unknown field"}, status_code=400)
        if not isinstance(payload["customer_id"], int):
            return JSONResponse({"error": "invalid customer"}, status_code=422)
        saved[order_id] = payload["customer_id"]
        return {"order_id": order_id, "saved": True}

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(service, lifespan="off", log_level="warning", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Orders service failed to start")
                    await asyncio.sleep(.01)
            async with httpx.AsyncClient(trust_env=False) as http:
                spec = await http.get(f"http://127.0.0.1:{port}/openapi.json")
                spec.raise_for_status()

            # Isolate the fixture hostname from public DNS and outbound networks.
            resolve = socket.getaddrinfo
            send = httpx.AsyncHTTPTransport.handle_async_request

            def fixture_dns(host, *args, **kwargs):
                if host == "orders.example.org":
                    return resolve("93.184.216.34", *args, **kwargs)
                return resolve(host, *args, **kwargs)

            async def local_only(transport, req):
                assert req.url.host == "93.184.216.34"
                assert req.headers["host"].split(":")[0] == "orders.example.org"
                assert req.extensions["sni_hostname"] == "orders.example.org"
                req.url = req.url.copy_with(host="127.0.0.1", port=port)
                return await send(transport, req)

            monkeypatch.setattr(socket, "getaddrinfo", fixture_dns)
            monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", local_only)
            yield spec.content, saved, calls
        finally:
            server.should_exit = True
            await task


async def test_orders_lifecycle(client, sessions, scopes, orders):
    spec, saved, calls = orders
    own, staging, _ = scopes
    user, outsider = account(own, "DEVELOPER"), account(staging, "VIEWER")
    async with sessions.begin() as db:
        db.add_all([user, outsider, Policy(**own, action_type="parameter_rename", tier="AUTO_ELIGIBLE")])
    client.headers.update(headers(user))
    url = "integrations/import/openapi"
    files = {"file": ("orders.json", spec, "application/json")}
    preview = await client.post(url+"?dry_run=true", files=files)
    assert preview.status_code == 200, preview.text
    assert preview.json()["endpoints_discovered"] == 1 and not calls
    assert not (await client.get("graph/search")).json()
    imported = await client.post(url, files=files)
    assert imported.status_code == 200, imported.text
    api_id = imported.json()["apis"][0]["api_id"]
    assert api_id and not calls

    async def execute(order_id, body, corr):
        return await client.post("broker/execute", headers={"X-Correlation-ID":corr},
            json=dict(api_id=api_id, endpoint_path=f"/orders/{order_id}", method="PUT", body=body))

    valid = await execute(41, {"customer_id": 7}, str(uuid.uuid4()))
    assert valid.json()["status"] == "success" and saved == {41: 7}, valid.text
    corr = str(uuid.uuid4())
    result = await execute(42, {"customerId": 8}, corr)
    assert result.json()["status"] == "recovered", result.text
    assert result.json()["attempt_count"] == 2 and saved == {41: 7, 42: 8}
    assert calls[1:] == [(42, {"customerId": 8}, corr), (42, {"customer_id": 8}, corr)]
    assert (await execute(42, {"customerId": 8}, corr)).status_code == 409
    assert len(calls) == 3
    async with sessions() as db:
        endpoint = (await db.scalars(select(ApiEndpoint).filter_by(api_id=uuid.UUID(api_id)))).one()
        ids = list(await db.scalars(select(RequestEvent.endpoint_id).filter_by(**own)))
        assert ids == [endpoint.id]*3

    # Follow the same one-hop API calls as the interactive explorer.
    node = (await client.get("graph/search?node_type=APPLICATION")).json()[0]["id"]
    for kind, relation in [("API", "CONTAINS_API"), ("ENDPOINT", "HAS_ENDPOINT"),
                           ("FAILURE_PATTERN", "AFFECTS"), ("RECOVERY_CASE", "RESOLVED_BY")]:
        page = (await client.get(f"graph/neighborhood/{node}?max_depth=1&include_evidence=true")).json()
        child, = [n for n in page["nodes"] if n["type"] == kind]
        link, = [e for e in page["edges"] if e["source"] == node and e["target"] == child["id"]]
        assert link["edge_type"] == relation and link["evidence_count"] >= 1
        node = child["id"]
        if kind == "FAILURE_PATTERN":
            assert child["attributes"]["occurrence_count"] == 1
            assert child["attributes"]["failure_class"] == "UNKNOWN_PARAMETER"
            inspector = (await client.get("graph/inspect/"+node)).json()
            assert inspector["recent"][0]["correlation_id"] == corr
    assert inspector["cases"][0]["node"] == node
    path = "graph/executions/" + corr
    trace = (await client.get(path)).json()
    assert [r["status"] for r in trace["requests"]] == [400, 200]
    assert trace["attempt"]["outcome"] == "SUCCESS"
    assert trace["attempt"]["case"] == inspector["cases"][0]["id"]
    assert any(c["selected"] and c["safety"] and c["action"] == "parameter_rename"
               for c in trace["candidates"])
    assert {"CANDIDATE_SELECTED", "RECOVERY_SUCCESS"} <= {a["event"] for a in trace["audit"]}
    client.headers.update(headers(outsider))
    assert (await client.get(path)).status_code == 404
    assert (await client.get("graph/inspect/"+node)).status_code == 404

