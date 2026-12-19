"""Projets d'une organisation (exigence B1). Isolés par organisation : RLS + filtre applicatif."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from industria_api import audit
from industria_api.deps import OrgContext, now, require
from industria_api.security import Permission
from industria_api.tables import Project

router = APIRouter(prefix="/api/projects", tags=["projects"])

Sector = Literal["plastics", "pharma", "food", "brewing", "chemical", "other"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Description = Annotated[str, Field(max_length=5000)]

Viewer = Annotated[OrgContext, Depends(require(Permission.VIEW))]
Editor = Annotated[OrgContext, Depends(require(Permission.EDIT_PROJECTS))]

NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable.")


class ProjectIn(BaseModel):
    name: Name
    sector: Sector
    description: Description = ""


class ProjectPatch(BaseModel):
    name: Name | None = None
    sector: Sector | None = None
    description: Description | None = None


class ProjectOut(BaseModel):
    id: uuid.UUID
    name: str
    sector: str
    description: str
    created_at: datetime
    updated_at: datetime


def _out(p: Project) -> ProjectOut:
    return ProjectOut(
        id=p.id,
        name=p.name,
        sector=p.sector,
        description=p.description,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _get(ctx: OrgContext, project_id: uuid.UUID) -> Project:
    # Filtre explicite par organisation EN PLUS de la RLS : une ressource d'une autre
    # organisation répond 404, sans révéler son existence.
    project = ctx.db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.organization_id == ctx.org_id,
            Project.deleted_at.is_(None),
        )
    )
    if project is None:
        raise NOT_FOUND
    return project


@router.get("")
def list_projects(
    ctx: Viewer,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ProjectOut]:
    rows = ctx.db.scalars(
        select(Project)
        .where(Project.organization_id == ctx.org_id, Project.deleted_at.is_(None))
        .order_by(Project.updated_at.desc(), Project.id)
        .limit(limit)
        .offset(offset)
    )
    return [_out(p) for p in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectIn, ctx: Editor) -> ProjectOut:
    project = Project(organization_id=ctx.org_id, created_by=ctx.user.id, **body.model_dump())
    ctx.db.add(project)
    ctx.db.flush()
    ctx.db.refresh(project)
    audit.record(
        ctx.db,
        "project.created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="project",
        target_id=project.id,
    )
    return _out(project)


@router.get("/{project_id}")
def get_project(project_id: uuid.UUID, ctx: Viewer) -> ProjectOut:
    return _out(_get(ctx, project_id))


@router.patch("/{project_id}")
def update_project(project_id: uuid.UUID, body: ProjectPatch, ctx: Editor) -> ProjectOut:
    project = _get(ctx, project_id)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(project, field, value)
    project.updated_at = now()
    audit.record(
        ctx.db,
        "project.updated",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="project",
        target_id=project.id,
    )
    return _out(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: uuid.UUID, ctx: Editor) -> None:
    project = _get(ctx, project_id)
    project.deleted_at = now()  # suppression douce ; purge selon la politique de conservation
    audit.record(
        ctx.db,
        "project.deleted",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="project",
        target_id=project.id,
    )
