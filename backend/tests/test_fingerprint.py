import uuid

from app.broker.normalization import normalize_request
from app.failures.classifier import classify_failure
from app.failures.fingerprint import identity
from app.failures.patterns import DEFAULT_SCOPE


def example(path="/orders/123", method="GET", status=400, body=None, errors=None,
            api_id=uuid.UUID(int=25), scope=DEFAULT_SCOPE):
    req = normalize_request(correlation_id=uuid.uuid4(), api_id=api_id, endpoint_path=path,
                            method=method, body=body, headers={}, query_params={})
    failure = classify_failure(http_status=status, response_body=errors or {}, error=None,
                               api_id=api_id, endpoint_path=path, correlation_id=req.correlation_id)
    return identity(req, failure, scope)


def test_canonical_structure():
    first = example(body={"items": [{"a": 2, "b": True}], "password": "private"},
                    errors={"invalid": "x", "name": "x", "token": "private"})
    second = example(path="/orders/21bc0370-8e5e-4e65-b155-59d2eaf5ad92?secret=private",
                     body={"items": [{"b": False, "a": 9}]},
                     errors={"name": "y", "invalid": "y"})
    assert first == second
    fp, path, keys, schema = first
    assert fp.startswith("fp_v1_") and len(fp) == 70 and len(schema) == 64
    assert path == "/orders/{id}" and keys == ["invalid", "name"]
    assert "private" not in str(first)


def test_scope_and_structure_are_identity_inputs():
    baseline = example()
    alternatives = [example(path="/invoices/123"), example(method="POST"), example(status=401),
                    example(api_id=uuid.uuid4()), example(errors={"reason": ""}),
                    example(body={"a": 2}), example(body={"a": True}),
                    example(scope={**DEFAULT_SCOPE, "application_id": uuid.uuid4()}),
                    example(scope={**DEFAULT_SCOPE, "environment_id": uuid.uuid4()})]
    assert len({v[0] for v in [baseline, *alternatives]}) == len(alternatives) + 1
