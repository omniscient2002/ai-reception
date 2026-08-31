import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.application import receptionist_test_executor, receptionist_test_service
from receptionist.application import receptionist_version_service as service
from receptionist.domain.rbac import CALL_READ, POLICY_PUBLISH, RECEPTIONIST_TEST, UserContext, require
from receptionist.infrastructure.db.models import ReceptionistTestRun, ReceptionistVersion

router = APIRouter(prefix="/v1/admin/receptionist", tags=["admin"])


def _authorize(caller: CallerContext, permission: str) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    require(ctx, permission)
    return ctx


def _version_dict(v: ReceptionistVersion) -> dict[str, object]:
    return {
        "id": str(v.id),
        "status": v.status,
        "config": v.config,
        "created_by": v.created_by,
        "created_at": v.created_at.isoformat() if v.created_at else None,
        "published_at": v.published_at.isoformat() if v.published_at else None,
    }


class DraftRequest(BaseModel):
    config: dict[str, Any]


@router.get("/versions")
async def list_versions(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, CALL_READ)
    async with rls_uow_factory(caller.tenant_id) as tx:
        versions = await service.list_versions(tx.session, caller.tenant_id)
    return {"items": [_version_dict(v) for v in versions]}


@router.get("/versions/{version_id}")
async def get_version(version_id: uuid.UUID, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, CALL_READ)
    async with rls_uow_factory(caller.tenant_id) as tx:
        version = (await tx.session.get(ReceptionistVersion, version_id))
        if version is None or version.tenant_id != caller.tenant_id:
            raise HTTPException(status_code=404, detail="version not found")
        return _version_dict(version)


@router.put("/draft")
async def save_draft(body: DraftRequest, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, POLICY_PUBLISH)
    try:
        async with rls_uow_factory(caller.tenant_id) as tx:
            draft = await service.save_draft(tx.session, caller.tenant_id, body.config, caller.actor)
            await tx.session.commit()
    except service.ReceptionistVersionError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    return _version_dict(draft)


@router.post("/publish")
async def publish(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, POLICY_PUBLISH)
    try:
        async with rls_uow_factory(caller.tenant_id) as tx:
            version = await service.publish(tx.session, caller.tenant_id, caller.actor)
            await tx.session.commit()
    except service.ReceptionistVersionError as exc:
        raise HTTPException(status_code=422, detail=exc.message) from exc
    return _version_dict(version)


@router.post("/versions/{version_id}/rollback")
async def rollback(version_id: uuid.UUID, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, POLICY_PUBLISH)
    try:
        async with rls_uow_factory(caller.tenant_id) as tx:
            version = await service.rollback(tx.session, caller.tenant_id, version_id, caller.actor)
            await tx.session.commit()
    except service.ReceptionistVersionError as exc:
        code = exc.code
        status = 404 if code == "version_not_found" else 422
        raise HTTPException(status_code=status, detail=exc.message) from exc
    return _version_dict(version)


def _test_run_dict(r: ReceptionistTestRun) -> dict[str, object]:
    return {
        "id": str(r.id),
        "receptionist_version_id": str(r.receptionist_version_id),
        "scenario_id": r.scenario_id,
        "input": r.input,
        "status": r.status,
        "error_code": r.error_code,
        "error_message": r.error_message,
        "result": r.result,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "completed_at": r.completed_at.isoformat() if r.completed_at else None,
    }


class TestRunRequest(BaseModel):
    version_id: uuid.UUID
    scenario_id: str
    input: str | None = None
    idempotency_key: str | None = None


@router.post("/test-runs")
async def create_test_run(body: TestRunRequest, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, RECEPTIONIST_TEST)
    idempotency_key = body.idempotency_key or str(uuid.uuid4())
    try:
        async with rls_uow_factory(caller.tenant_id) as tx:
            run = await receptionist_test_service.create_test_run(
                tx.session, caller.tenant_id, body.version_id, body.scenario_id,
                body.input, caller.actor, idempotency_key,
            )
            await tx.session.commit()
    except receptionist_test_service.ReceptionistTestError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc

    if run.status == "QUEUED":
        asyncio.create_task(
            receptionist_test_executor.execute_test_run(caller.tenant_id, run.id)
        )
    return _test_run_dict(run)


@router.get("/test-runs")
async def list_test_runs(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, RECEPTIONIST_TEST)
    async with rls_uow_factory(caller.tenant_id) as tx:
        runs = await receptionist_test_service.list_test_runs(tx.session, caller.tenant_id)
    return {"items": [_test_run_dict(r) for r in runs]}


@router.get("/test-runs/{run_id}")
async def get_test_run(run_id: uuid.UUID, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, RECEPTIONIST_TEST)
    async with rls_uow_factory(caller.tenant_id) as tx:
        run = await receptionist_test_service.get_test_run(tx.session, caller.tenant_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="test run not found")
        return _test_run_dict(run)


@router.post("/test-runs/{run_id}/cancel")
async def cancel_test_run(run_id: uuid.UUID, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, RECEPTIONIST_TEST)
    try:
        async with rls_uow_factory(caller.tenant_id) as tx:
            run = await receptionist_test_service.transition(
                tx.session, caller.tenant_id, run_id, "CANCELLED",
                allowed_from={"QUEUED", "RUNNING"},
            )
            await tx.session.commit()
    except receptionist_test_service.ReceptionistTestError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    return _test_run_dict(run)
