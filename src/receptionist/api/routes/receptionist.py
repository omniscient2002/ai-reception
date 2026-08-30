import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.application import receptionist_version_service as service
from receptionist.domain.rbac import CALL_READ, POLICY_PUBLISH, UserContext, require
from receptionist.infrastructure.db.models import ReceptionistVersion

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
