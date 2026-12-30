"""The import boundary handles untrusted documents without network access."""
import json

import pytest

from app.registry.importers import parse
from app.registry.safe_spec import Invalid, MASK, MAX_BYTES, load


def spec():
    return {"openapi":"3.0.3", "info":{"title":"Accounts", "version":"2"},
            "servers":[{"url":"https://accounts.example.org"}],
            "paths":{"/accounts":{"get":{"responses":{"200":{"description":"ok"}}}}}}


def collection(url):
    return {"info":{"name":"Store","schema":"https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
            "item":[{"name":"List","request":{"method":"GET","url":url}}]}


def test_size_and_depth_boundaries():
    assert load(b"{}".ljust(MAX_BYTES), allow_yaml=False) == ({}, False)
    with pytest.raises(Invalid, match="file_too_large"):
        load(b"{}".ljust(MAX_BYTES+1), allow_yaml=False)
    for yaml in (True,False):
        value = {}
        for _ in range(19):
            value = {"a":value}
        data = b"a: " + b"["*19 + b"]"*19 if yaml else json.dumps(value).encode()
        load(data, allow_yaml=yaml)
        with pytest.raises(Invalid, match="max_depth"):
            load(b"a: " + b"["*20 + b"]"*20 if yaml else json.dumps({"a":value}).encode(), allow_yaml=yaml)


@pytest.mark.parametrize("raw", [
    b"not: [valid", b"a: !!python/object:example {}", b"a: &ref [*ref]", b"a: !!binary YQ==",
    b'{"a":0,"a":1}', b"a: 1\na: 2", b'{"a":NaN}', b'{"x":"\\ud800"}',
    b'{"x":"\\u0000"}', b"\xff", b"a:\n---\nb: c", b"[]", b"["*2000,
])
def test_invalid_inputs(raw):
    with pytest.raises(Invalid):
        load(raw, allow_yaml=True)


@pytest.mark.parametrize("url", [
    "http://localhost", "http://127.0.0.1", "http://[::1]", "http://10.0.0.1",
    "http://169.254.169.254", "https://one:pw@example.org", "https://example.org#fragment",
    "https://example.org?key=private", "file:///tmp", "https://example.org/../etc",
    "https://example.org/%2e%2e/x", "https://example.org:99999", "https://example.org\\@other.org",
    "http://0x7f000001", "http://2130706433", "http://0177.1",
])
def test_unsafe_base_url(url):
    doc = spec()
    doc["servers"][0]["url"] = url
    with pytest.raises(Invalid):
        parse(json.dumps(doc).encode(), "openapi")


@pytest.mark.parametrize("ref,code", [
    ("https://example.org/other","external_reference"),
    ("file:///tmp/test","external_reference"),("#/missing","missing_reference"),
    ("#/components/schemas/A","circular_reference"),("#","circular_reference"),
])
def test_all_reference_targets_checked(ref, code):
    doc = spec()
    doc["components"] = {"schemas":{"A":{"$ref":ref}}}
    with pytest.raises(Invalid, match=code):
        parse(json.dumps(doc).encode(), "openapi")


def test_indirect_cycle_and_shared_reference():
    doc = spec()
    doc["components"] = {"schemas":{"A":{"$ref":"#/components/schemas/B"},
                                     "B":{"items":{"$ref":"#/components/schemas/A"}}}}
    with pytest.raises(Invalid) as error:
        parse(json.dumps(doc).encode(), "openapi")
    assert error.value.detail["path"] == "#/components/schemas/B/items/$ref"
    doc["components"]["schemas"]["B"] = {"type":"string"}
    doc["components"]["schemas"]["C"] = {"$ref":"#/components/schemas/B"}
    assert parse(json.dumps(doc).encode(), "openapi")["schemas_parsed"] == 3


@pytest.mark.parametrize("value", ["Bearer SECRET_VALUE", "api_key=SECRET_VALUE",
    "Authorization: SECRET_VALUE", "-----BEGIN PRIVATE KEY----- SECRET_VALUE"])
def test_secret_free_catalog(value):
    doc = spec()
    doc["paths"]["/accounts"]["get"]["summary"] = value
    catalog = parse(json.dumps(doc).encode(), "openapi")
    assert MASK in catalog["warnings"] and "SECRET_VALUE" not in json.dumps(catalog)


def test_openapi_parameters_extensions_and_servers():
    doc = spec()
    doc["servers"] = [{"url":"https://{service}.example.org/v2","variables":{"service":{"default":"test"}}}]
    doc["paths"]["/accounts"]["get"]["parameters"] = [
        {"name":"active","in":"query","schema":{"type":"boolean","example":True}}]
    catalog = parse(json.dumps(doc).encode(),"openapi")
    assert catalog["apis"][0]["host"] == "test.example.org"
    param = catalog["apis"][0]["operations"][0]["parameters"][0]
    assert param["schema"] == {"type":"boolean"}
    del doc["servers"]
    with pytest.raises(Invalid, match="base_url_required"):
        parse(json.dumps(doc).encode(),"openapi")
    assert parse(json.dumps(doc).encode(),"openapi","https://api.example.org")["apis"][0]["host"] == "api.example.org"


def test_postman_structured_url_and_multiple_servers():
    doc = collection({"protocol":"https","host":["store","example","org"],"path":["products",":id"],
                      "query":[{"key":"active","value":"SECRET_VALUE"}]})
    doc["item"] += collection("https://other.example.org/health")["item"]
    result = parse(json.dumps(doc).encode(),"postman")
    assert len(result["apis"]) == 2 and "SECRET_VALUE" not in str(result)
    assert result["apis"][0]["operations"][0]["path"] == "/products/{id}"


def test_wrong_versions_and_unresolved_hosts():
    doc = collection("{{baseUrl}}/test")
    with pytest.raises(Invalid, match="base_url_required"):
        parse(json.dumps(doc).encode(),"postman")
    doc["info"]["schema"] = "2.0"
    with pytest.raises(Invalid, match="expected_postman_2_1"):
        parse(json.dumps(doc).encode(),"postman")
    with pytest.raises(Invalid, match="expected_openapi_3"):
        parse(json.dumps(dict(spec(), openapi="2.0")).encode(),"openapi")
