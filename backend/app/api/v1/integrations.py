"""Catalog-only imports. No execution, remote schema resolution or script hooks."""
import hashlib
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.auth.scope import scope_of
from app.database import get_db
from app.failures.fingerprint import digest, normalized_path
from app.failures.patterns import node
from app.models.application import ApiSpecImport
from app.models.graph import GraphEdge, GraphNode
from app.models.recovery import AuditEvent
from app.models.registry import Api, ApiEndpoint, ApiParameter, ApiVersion
from app.registry.importers import parse
from app.registry.safe_spec import Invalid, MAX_BYTES

router = APIRouter(prefix="/integrations")
TYPES = {"openapi": "OPENAPI_3", "postman": "POSTMAN_2"}


def register(db, scope, catalog, import_id=None):
    """All groups are new, so only the application graph node can pre-exist."""
    parent = node(db, scope, "APPLICATION", str(scope["application_id"]), "Application", {})
    for group in catalog["apis"]:
        api = Api(**scope, id=uuid.uuid4(), name=group["name"], base_url=group["base_url"],
                  registered_host=group["host"])
        db.add(api)
        group["api_id"] = str(api.id)
        root = GraphNode(**scope, id=uuid.uuid4(), node_type="API", external_id=str(api.id), label=api.name)
        db.add(root)
        links = [(parent, root.id, "CONTAINS_API")]
        known = set()
        for op in group["operations"]:
            path, method = op["path"], op["method"]
            match = normalized_path(path)
            endpoint = ApiEndpoint(api=api, id=uuid.uuid4(), path=path, match_path=match,
                                   method=method, description=op["title"],
                                   is_idempotent=method in ("GET", "HEAD", "OPTIONS"))
            db.add(endpoint)
            op["endpoint_id"] = str(endpoint.id)
            db.add(ApiVersion(endpoint=endpoint, version_string=catalog["version"],
                              schema_snapshot={**op["schema"], "parameters":op["parameters"],
                                               "import_id":str(import_id) if import_id else None}))
            for p in op["parameters"]:
                db.add(ApiParameter(endpoint=endpoint, name=p["name"], location=p["location"],
                                    data_type=p["data_type"], is_required=p["is_required"]))
            key = digest([str(api.id), method, match])
            if key not in known:
                known.add(key)
                child = GraphNode(**scope, id=uuid.uuid4(), node_type="ENDPOINT", external_id=key,
                                  label=f"{method} {match}"[:256], attributes={"method":method, "path":match})
                db.add(child)
                links.append((root.id, child.id, "HAS_ENDPOINT"))
        db.flush()
        for source, target, kind in links:
            db.add(GraphEdge(**scope, source_node_id=source, target_node_id=target, edge_type=kind,
                             provenance={"source":"catalog_import"}))
    db.flush()


def summary(catalog):
    return dict(api_name=catalog["name"], endpoints_discovered=catalog["endpoints_discovered"],
                schemas_parsed=catalog["schemas_parsed"], warnings=catalog["warnings"],
                apis=[dict(name=a["name"], base_url=a["base_url"], api_id=a.get("api_id"),
                           endpoints=len(a["operations"])) for a in catalog["apis"]])


async def audit(db, kind, checksum, status, catalog=None, error=None, import_id=None):
    scope = scope_of(db)
    import_id = import_id or uuid.uuid4()
    details = summary(catalog) if catalog else {"error":error}
    # Store only the normalized projection, never file bytes, scripts or the client filename.
    record = ApiSpecImport(**scope, id=import_id, spec_type=TYPES[kind],
        spec_version=catalog["spec_version"] if catalog else "unknown",
        filename=f"{kind}-{checksum[:12]}", checksum=checksum, status=status,
        raw_spec={"catalog":catalog, "summary":details, "actor_id":str(db.info["actor_id"])},
        warnings=catalog["warnings"] if catalog else [error])
    db.add(record)
    db.add(AuditEvent(**scope, actor_id=db.info["actor_id"], event_type="API_SPEC_IMPORT",
                      detail={"import_id":str(import_id), "status":status, "format":kind, "error":error}))
    await db.flush()
    return str(import_id)


@router.post("/import/openapi", summary="Preview or register OpenAPI 3.x JSON or YAML")
@router.post("/import/postman", summary="Preview or register a Postman 2.1 collection")
async def import_spec(
    request: Request,
    file: UploadFile = File(...),
    application_id: uuid.UUID | None = Form(None),
    environment_id: uuid.UUID | None = Form(None),
    dry_run: bool = Form(False),
    preview: bool = Query(False, alias="dry_run"),
    base_url: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
):
    scope = scope_of(db)
    dry_run = dry_run or preview
    form = await request.form()
    if any(len(form.getlist(k)) > 1 for k in ("application_id","environment_id","dry_run","file","base_url")):
        raise HTTPException(422, "Duplicate multipart field")
    if len(request.query_params.getlist("dry_run")) > 1:
        raise HTTPException(422, "Duplicate dry_run field")
    if (application_id or environment_id) and (application_id, environment_id) != (
            scope["application_id"], scope["environment_id"]):
        raise HTTPException(404, "Scope not found")
    kind = request.scope["route"].path.rsplit("/", 1)[1]
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Specification exceeds 5 MiB")
    checksum = hashlib.sha256(data).hexdigest()
    try:
        catalog = await run_in_threadpool(parse, data, kind, base_url)
    except Invalid as exc:
        result = {"detail":exc.detail}
        if not dry_run:
            result["import_id"] = await audit(db, kind, checksum, "FAILED", error=exc.detail["code"])
        return JSONResponse(result, status_code=422)
    names = [a["name"] for a in catalog["apis"]]
    conflict = await db.scalar(select(Api.id).filter_by(**scope).where(Api.name.in_(names)).limit(1))
    if dry_run:
        return dict(**summary(catalog), status="PREVIEW", name_conflict=bool(conflict),
                    import_id=None, catalog=catalog)
    if not conflict:
        try:
            async with db.begin_nested():
                import_id = uuid.uuid4()
                await db.run_sync(register, scope, catalog, import_id)
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23505":
                raise
            conflict = True
    if conflict:
        key = await audit(db, kind, checksum, "FAILED", error="name_conflict")
        return JSONResponse({"detail":{"code":"name_conflict"}, "import_id":key}, status_code=409)
    key = await audit(db, kind, checksum, "COMPLETED", catalog=catalog, import_id=import_id)
    return dict(**summary(catalog), import_id=key, status="COMPLETED")


@router.get("/imports")
async def history(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                  db: AsyncSession = Depends(get_db)):
    item = ApiSpecImport
    rows = await db.execute(select(item.id.label("import_id"), item.spec_type, item.spec_version,
        item.status, item.imported_at, item.raw_spec["summary"].label("summary"),
        item.raw_spec["actor_id"].label("actor_id")).filter_by(**scope_of(db))
        .order_by(item.imported_at.desc(), item.id).offset(offset).limit(limit))
    return [dict(r) for r in rows.mappings()]


@router.get("/imports/{import_id}")
async def detail(import_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    row = await db.scalar(select(ApiSpecImport).filter_by(**scope_of(db), id=import_id))
    if not row:
        raise HTTPException(404, "Import not found")
    return dict(import_id=row.id, spec_type=row.spec_type, status=row.status, imported_at=row.imported_at,
                summary=row.raw_spec.get("summary"), catalog=row.raw_spec.get("catalog"))
