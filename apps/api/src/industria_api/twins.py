"""Jumeaux, versions immuables, scénarios et runs (exigences B2, B4, B6, C1 à C4, C7)."""

import csv
import io
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, StringConstraints
from sim_core.contract import Model
from sim_core.solver import MAX_POINTS, ParameterError, SolverSettings, validate
from sqlalchemy import func, select

from industria_api import audit, report
from industria_api.config import get_settings
from industria_api.deps import OrgContext, now, require
from industria_api.library import ModelCard, card, get_model
from industria_api.security import Permission
from industria_api.tables import Organization, Project, Scenario, SimulationRun, Twin, TwinVersion

router = APIRouter(prefix="/api", tags=["twins"])

Viewer = Annotated[OrgContext, Depends(require(Permission.VIEW))]
Editor = Annotated[OrgContext, Depends(require(Permission.EDIT))]
Runner = Annotated[OrgContext, Depends(require(Permission.RUN_SIMULATIONS))]

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
VarName = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Values = Annotated[dict[VarName, float], Field(max_length=100)]


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} introuvable.")


def _invalid(error: ParameterError) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {"message": "Entrées invalides.", "problems": error.problems},
    )


# --- Schémas ---------------------------------------------------------------------------------


class TwinIn(BaseModel):
    name: Name
    model_id: Annotated[str, StringConstraints(max_length=80)]


class VersionIn(BaseModel):
    parameters: Values = {}
    initial_state: Values = {}
    comment: Annotated[str, StringConstraints(max_length=500)] = ""


class SettingsIn(BaseModel):
    horizon_s: Annotated[float, Field(gt=0, le=1e9)] | None = None
    method: Literal["RK45", "DOP853", "BDF", "Radau", "LSODA"] | None = None
    rtol: Annotated[float, Field(ge=1e-12, le=1e-2)] = 1e-6
    atol: Annotated[float, Field(gt=0, le=1)] = 1e-9
    n_points: Annotated[int, Field(ge=2, le=MAX_POINTS)] = 501


class ScenarioIn(BaseModel):
    name: Name
    overrides: Values = {}
    initial_state: Values = {}
    settings: SettingsIn = SettingsIn()


class VersionOut(BaseModel):
    id: uuid.UUID
    number: int
    model_id: str
    model_version: str
    parameters: dict[str, float]
    initial_state: dict[str, float]
    comment: str
    created_at: datetime


class TwinOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    model_id: str
    created_at: datetime
    latest_version: VersionOut


class TwinDetail(TwinOut):
    versions: list[VersionOut]
    model: ModelCard


class ScenarioOut(BaseModel):
    id: uuid.UUID
    twin_version_id: uuid.UUID
    name: str
    overrides: dict[str, float]
    initial_state: dict[str, float]
    settings: dict[str, Any]
    created_at: datetime


class RunSummary(BaseModel):
    id: uuid.UUID
    scenario_id: uuid.UUID
    status: str
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None


class RunDetail(RunSummary):
    twin_id: uuid.UUID
    twin_name: str
    scenario_name: str
    model_id: str
    model_version: str
    inputs: dict[str, Any]
    sim_core_version: str | None
    fingerprint: str | None
    solver_report: dict[str, Any] | None
    warnings: list[dict[str, str]]
    result: dict[str, Any] | None
    cpu_seconds: float | None
    model: ModelCard


# --- Accès filtrés par organisation (RLS + filtre explicite) ---------------------------------


def _project(ctx: OrgContext, project_id: uuid.UUID) -> Project:
    p = ctx.db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.organization_id == ctx.org_id,
            Project.deleted_at.is_(None),
        )
    )
    if p is None:
        raise _not_found("Projet")
    return p


def _twin(ctx: OrgContext, twin_id: uuid.UUID) -> Twin:
    t = ctx.db.scalar(
        select(Twin).where(
            Twin.id == twin_id, Twin.organization_id == ctx.org_id, Twin.deleted_at.is_(None)
        )
    )
    if t is None:
        raise _not_found("Jumeau")
    return t


def _version(ctx: OrgContext, version_id: uuid.UUID) -> TwinVersion:
    v = ctx.db.scalar(
        select(TwinVersion).where(
            TwinVersion.id == version_id, TwinVersion.organization_id == ctx.org_id
        )
    )
    if v is None:
        raise _not_found("Version")
    return v


def _scenario(ctx: OrgContext, scenario_id: uuid.UUID) -> Scenario:
    s = ctx.db.scalar(
        select(Scenario).where(Scenario.id == scenario_id, Scenario.organization_id == ctx.org_id)
    )
    if s is None:
        raise _not_found("Scénario")
    return s


def _run(ctx: OrgContext, run_id: uuid.UUID) -> SimulationRun:
    r = ctx.db.scalar(
        select(SimulationRun).where(
            SimulationRun.id == run_id, SimulationRun.organization_id == ctx.org_id
        )
    )
    if r is None:
        raise _not_found("Run")
    return r


def _versions(ctx: OrgContext, twin_id: uuid.UUID) -> list[TwinVersion]:
    return list(
        ctx.db.scalars(
            select(TwinVersion)
            .where(TwinVersion.twin_id == twin_id)
            .order_by(TwinVersion.number.desc())
        )
    )


def _version_out(v: TwinVersion) -> VersionOut:
    return VersionOut(
        id=v.id,
        number=v.number,
        model_id=v.model_id,
        model_version=v.model_version,
        parameters=v.parameters,
        initial_state=v.initial_state,
        comment=v.comment,
        created_at=v.created_at,
    )


def _twin_out(t: Twin, latest: TwinVersion) -> TwinOut:
    return TwinOut(
        id=t.id,
        project_id=t.project_id,
        name=t.name,
        model_id=t.model_id,
        created_at=t.created_at,
        latest_version=_version_out(latest),
    )


def _scenario_out(s: Scenario) -> ScenarioOut:
    return ScenarioOut(
        id=s.id,
        twin_version_id=s.twin_version_id,
        name=s.name,
        overrides=s.overrides,
        initial_state=s.initial_state,
        settings=s.settings,
        created_at=s.created_at,
    )


def _run_summary(r: SimulationRun) -> RunSummary:
    return RunSummary(
        id=r.id,
        scenario_id=r.scenario_id,
        status=r.status,
        queued_at=r.queued_at,
        started_at=r.started_at,
        finished_at=r.finished_at,
        error=r.error,
    )


def _new_version(
    ctx: OrgContext, twin: Twin, model: Model, body: VersionIn, number: int
) -> TwinVersion:
    try:
        inputs = validate(model, body.parameters, body.initial_state)
    except ParameterError as e:
        raise _invalid(e) from e
    version = TwinVersion(
        organization_id=ctx.org_id,
        twin_id=twin.id,
        number=number,
        model_id=model.id,
        model_version=model.version,
        parameters=inputs.parameters,
        initial_state=inputs.initial_state,
        comment=body.comment,
        created_by=ctx.user.id,
    )
    ctx.db.add(version)
    ctx.db.flush()
    audit.record(
        ctx.db,
        "twin.version_created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="twin",
        target_id=twin.id,
        number=number,
    )
    return version


# --- Jumeaux et versions ---------------------------------------------------------------------


@router.post("/projects/{project_id}/twins", status_code=status.HTTP_201_CREATED)
def create_twin(project_id: uuid.UUID, body: TwinIn, ctx: Editor) -> TwinOut:
    _project(ctx, project_id)
    model = get_model(body.model_id)
    twin = Twin(
        organization_id=ctx.org_id,
        project_id=project_id,
        name=body.name,
        model_id=model.id,
        created_by=ctx.user.id,
    )
    ctx.db.add(twin)
    ctx.db.flush()
    version = _new_version(ctx, twin, model, VersionIn(comment="Valeurs par défaut du modèle"), 1)
    audit.record(
        ctx.db,
        "twin.created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="twin",
        target_id=twin.id,
        model=model.id,
    )
    return _twin_out(twin, version)


@router.get("/projects/{project_id}/twins")
def list_twins(project_id: uuid.UUID, ctx: Viewer) -> list[TwinOut]:
    _project(ctx, project_id)
    twins = ctx.db.scalars(
        select(Twin)
        .where(
            Twin.project_id == project_id,
            Twin.organization_id == ctx.org_id,
            Twin.deleted_at.is_(None),
        )
        .order_by(Twin.created_at.desc())
    ).all()
    return [_twin_out(t, _versions(ctx, t.id)[0]) for t in twins]


@router.get("/twins/{twin_id}")
def get_twin(twin_id: uuid.UUID, ctx: Viewer) -> TwinDetail:
    twin = _twin(ctx, twin_id)
    versions = _versions(ctx, twin.id)
    base = _twin_out(twin, versions[0])
    return TwinDetail(
        **base.model_dump(),
        versions=[_version_out(v) for v in versions],
        model=card(get_model(twin.model_id)),
    )


@router.post("/twins/{twin_id}/versions", status_code=status.HTTP_201_CREATED)
def create_version(twin_id: uuid.UUID, body: VersionIn, ctx: Editor) -> VersionOut:
    twin = _twin(ctx, twin_id)
    last = ctx.db.scalar(select(func.max(TwinVersion.number)).where(TwinVersion.twin_id == twin.id))
    return _version_out(_new_version(ctx, twin, get_model(twin.model_id), body, (last or 0) + 1))


@router.delete("/twins/{twin_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_twin(twin_id: uuid.UUID, ctx: Editor) -> None:
    twin = _twin(ctx, twin_id)
    twin.deleted_at = now()
    audit.record(
        ctx.db,
        "twin.deleted",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="twin",
        target_id=twin.id,
    )


# --- Scénarios -------------------------------------------------------------------------------


@router.post("/twin-versions/{version_id}/scenarios", status_code=status.HTTP_201_CREATED)
def create_scenario(version_id: uuid.UUID, body: ScenarioIn, ctx: Editor) -> ScenarioOut:
    version = _version(ctx, version_id)
    _twin(ctx, version.twin_id)  # jumeau non supprimé
    model = get_model(version.model_id, version.model_version)
    try:
        validate(
            model,
            version.parameters | body.overrides,
            version.initial_state | body.initial_state,
            SolverSettings(**body.settings.model_dump()),
        )
    except ParameterError as e:
        raise _invalid(e) from e
    scenario = Scenario(
        organization_id=ctx.org_id,
        twin_version_id=version.id,
        name=body.name,
        overrides=body.overrides,
        initial_state=body.initial_state,
        settings=body.settings.model_dump(),
        created_by=ctx.user.id,
    )
    ctx.db.add(scenario)
    ctx.db.flush()
    audit.record(
        ctx.db,
        "scenario.created",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="scenario",
        target_id=scenario.id,
    )
    return _scenario_out(scenario)


@router.get("/twins/{twin_id}/scenarios")
def list_scenarios(twin_id: uuid.UUID, ctx: Viewer) -> list[ScenarioOut]:
    twin = _twin(ctx, twin_id)
    rows = ctx.db.scalars(
        select(Scenario)
        .join(TwinVersion, TwinVersion.id == Scenario.twin_version_id)
        .where(TwinVersion.twin_id == twin.id)
        .order_by(Scenario.created_at.desc())
    )
    return [_scenario_out(s) for s in rows]


# --- Runs ------------------------------------------------------------------------------------


@router.post("/scenarios/{scenario_id}/runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(scenario_id: uuid.UUID, ctx: Runner) -> RunSummary:
    scenario = _scenario(ctx, scenario_id)
    version = _version(ctx, scenario.twin_version_id)
    model = get_model(version.model_id, version.model_version)
    active = ctx.db.scalar(
        select(func.count())
        .select_from(SimulationRun)
        .where(
            SimulationRun.organization_id == ctx.org_id,
            SimulationRun.status.in_(("queued", "running")),
        )
    )
    if (active or 0) >= get_settings().max_active_runs_per_org:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Trop de runs en cours pour votre organisation. Patientez.",
        )
    settings = SolverSettings(**scenario.settings)
    try:
        inputs = validate(
            model,
            version.parameters | scenario.overrides,
            version.initial_state | scenario.initial_state,
            settings,
        )
    except ParameterError as e:
        raise _invalid(e) from e
    run = SimulationRun(
        organization_id=ctx.org_id,
        scenario_id=scenario.id,
        status="queued",
        model_id=model.id,
        model_version=model.version,
        requested_by=ctx.user.id,
        inputs={
            "parameters": inputs.parameters,
            "initial_state": inputs.initial_state,
            "settings": scenario.settings
            | {"horizon_s": inputs.horizon_s, "method": inputs.method},
        },
    )
    ctx.db.add(run)
    ctx.db.flush()
    audit.record(
        ctx.db,
        "run.queued",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="run",
        target_id=run.id,
    )
    return _run_summary(run)


@router.get("/scenarios/{scenario_id}/runs")
def list_runs(scenario_id: uuid.UUID, ctx: Viewer) -> list[RunSummary]:
    scenario = _scenario(ctx, scenario_id)
    rows = ctx.db.scalars(
        select(SimulationRun)
        .where(SimulationRun.scenario_id == scenario.id)
        .order_by(SimulationRun.queued_at.desc())
        .limit(100)
    )
    return [_run_summary(r) for r in rows]


class TwinRun(RunSummary):
    scenario_name: str


@router.get("/twins/{twin_id}/runs")
def list_twin_runs(twin_id: uuid.UUID, ctx: Viewer) -> list[TwinRun]:
    """Runs de tous les scénarios du jumeau, les plus récents d'abord (choix d'une comparaison)."""
    twin = _twin(ctx, twin_id)
    rows = ctx.db.execute(
        select(SimulationRun, Scenario.name)
        .join(Scenario, Scenario.id == SimulationRun.scenario_id)
        .join(TwinVersion, TwinVersion.id == Scenario.twin_version_id)
        .where(TwinVersion.twin_id == twin.id)
        .order_by(SimulationRun.queued_at.desc())
        .limit(100)
    )
    return [TwinRun(**_run_summary(r).model_dump(), scenario_name=name) for r, name in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, ctx: Viewer) -> RunDetail:
    r = _run(ctx, run_id)
    scenario = _scenario(ctx, r.scenario_id)
    twin = ctx.db.get_one(Twin, _version(ctx, scenario.twin_version_id).twin_id)
    return RunDetail(
        **_run_summary(r).model_dump(),
        twin_id=twin.id,
        twin_name=twin.name,
        scenario_name=scenario.name,
        model_id=r.model_id,
        model_version=r.model_version,
        inputs=r.inputs,
        sim_core_version=r.sim_core_version,
        fingerprint=r.fingerprint,
        solver_report=r.solver_report,
        warnings=r.warnings or [],
        result=r.result,
        cpu_seconds=r.cpu_seconds,
        model=card(get_model(r.model_id, r.model_version)),
    )


@router.get("/runs/{run_id}/export.csv")
def export_run_csv(
    run_id: uuid.UUID,
    ctx: Viewer,
    sep: Annotated[Literal["comma", "semicolon"], Query()] = "comma",
) -> Response:
    r = _run(ctx, run_id)
    if r.status != "succeeded" or r.result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce run n'a pas de résultat à exporter.")
    # Ordre du modèle : JSONB ne conserve pas l'ordre des clés.
    names = [v.name for v in get_model(r.model_id, r.model_version).states]
    units = r.result["units"]
    buffer = io.StringIO()
    # Uniquement des nombres et des noms de variables issus de la bibliothèque : pas de risque
    # d'injection de formule à l'ouverture dans un tableur.
    semicolon = sep == "semicolon"
    writer = csv.writer(buffer, delimiter=";" if semicolon else ",")
    # Le format point-virgule vise Excel en français : virgule décimale.
    num = (lambda x: repr(x).replace(".", ",")) if semicolon else repr
    spatial = "position_m" in r.result
    axis = r.result["position_m"] if spatial else r.result["time_s"]
    writer.writerow(["x [m]" if spatial else "t [s]", *(f"{n} [{units[n]}]" for n in names)])
    for i, t in enumerate(axis):
        writer.writerow([num(t), *(num(r.result["series"][n][i]) for n in names)])
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="run-{r.id}.csv"'},
    )


@router.get("/runs/{run_id}/report.pdf")
def export_run_report(run_id: uuid.UUID, ctx: Viewer) -> Response:
    r = _run(ctx, run_id)
    if r.status != "succeeded" or r.result is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce run n'a pas de résultat à exporter.")
    scenario = _scenario(ctx, r.scenario_id)
    twin = ctx.db.get_one(Twin, _version(ctx, scenario.twin_version_id).twin_id)
    org = ctx.db.get_one(Organization, ctx.org_id)
    html = report.build_html(
        r,
        get_model(r.model_id, r.model_version),
        twin=twin.name,
        scenario=scenario.name,
        org=org.name,
    )
    audit.record(
        ctx.db,
        "run.report_exported",
        org_id=ctx.org_id,
        actor=ctx.user.id,
        target_type="run",
        target_id=r.id,
    )
    return Response(
        report.render_pdf(html),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="rapport-{r.id}.pdf"'},
    )
