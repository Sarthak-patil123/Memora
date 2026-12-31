"""Installation authority and project selection are checked independently."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.access.routes import Access, Collection, Key, O, P, Version
from app.connectors.simulated import LABELS, SELECTORS, Invalid, Provider
from app.core.idempotency import prior, receipt
from simulation.replay import SCENARIOS, Replay, load, run

router = APIRouter(prefix="/api/v1/orgs", tags=["simulated sources"])


class Install(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider
    scenario: str = "S03"


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection: UUID
    selector: str


@router.get(O + "/connections", response_model=Collection)
def connections(w: Access, org: UUID) -> dict[str, Any]:
    w.authorize(org, action="connections.manage")
    return {
        "items": w.rows("""SELECT id,provider,scenario,lock_version AS version
        FROM connections WHERE org=:org AND active ORDER BY provider""")
    }


@router.get(O + "/simulations")
def simulations(w: Access, org: UUID) -> dict[str, list[str]]:
    w.authorize(org, action="connections.manage")
    options: dict[str, list[str]] = {provider: [] for provider in SELECTORS}
    for name in SCENARIOS:
        for provider in {s.provider for s in load(name).steps}:
            options[provider].append(name)
    return options


@router.post(O + "/connections", status_code=201)
def install(w: Access, org: UUID, key: Key, body: Install) -> dict[str, UUID]:
    w.authorize(org, action="connections.manage", lock=True)
    if body.scenario not in SCENARIOS or not any(
        s.provider == body.provider for s in load(body.scenario).steps
    ):
        raise HTTPException(422, "Unknown provider scenario")
    route = f"{org}/connections"
    previous = prior(w, route, key, body)
    if previous:
        w.required(
            "SELECT id FROM connections WHERE org=:org AND id=:id AND active",
            id=previous,
        )
        return {"id": previous}
    row = w.rows(
        "SELECT id,scenario FROM connections WHERE org=:org AND provider=:provider AND active",
        provider=body.provider,
    )
    if row:
        if row[0].scenario != body.scenario:
            raise HTTPException(
                409, "Disconnect the existing simulation before changing scenario"
            )
        result = row[0].id
    else:
        result = w.required(
            """INSERT INTO connections(org,provider,scenario)
            VALUES(:org,:provider,:scenario) RETURNING id""",
            provider=body.provider,
            scenario=body.scenario,
        ).id
        w.audit(
            "simulation.connect", result, provider=body.provider, scenario=body.scenario
        )
        w.bump()
    return receipt(w, route, key, body, result)


@router.delete(O + "/connections/{connection}", status_code=204)
def disconnect(w: Access, org: UUID, connection: UUID, version: Version) -> None:
    w.authorize(org, action="connections.manage", lock=True)
    row = w.required(
        "SELECT lock_version,active FROM connections WHERE org=:org AND id=:id",
        id=connection,
    )
    if not row.active:
        return
    if row.lock_version != version:
        raise HTTPException(409, "Reload installations")
    w.write(
        """UPDATE connections SET active=false,lock_version=lock_version+1
        WHERE org=:org AND id=:id""",
        id=connection,
    )
    w.audit("simulation.disconnect", connection)
    w.bump()


@router.get(P + "/catalog")
def catalog(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "sources.select")
    rows = w.rows(
        "SELECT id,provider,scenario FROM connections WHERE org=:org AND active ORDER BY provider"
    )
    return {
        "items": [
            {**row, "selector": SELECTORS[row.provider], "label": LABELS[row.provider]}
            for row in rows
        ]
    }


@router.post(P + "/sources", status_code=201)
def select(
    w: Access, org: UUID, project: UUID, key: Key, body: Selection
) -> dict[str, UUID]:
    w.authorize(org, project, "sources.select", lock=True)
    installation = w.required(
        "SELECT provider FROM connections WHERE org=:org AND id=:id AND active",
        id=body.connection,
    )
    if body.selector != SELECTORS[installation.provider]:
        raise HTTPException(422, "Selection outside the simulated catalog")
    route = f"{org}/projects/{project}/sources"
    previous = prior(w, route, key, body)
    if previous:
        return {"id": previous}
    rows = w.rows(
        """SELECT id FROM scopes WHERE org=:org AND project=:project
        AND connection=:connection AND selector=:selector""",
        **body.model_dump(),
    )
    if rows:
        result = rows[0].id
    else:
        result = w.required(
            """INSERT INTO scopes(org,project,connection,selector)
          VALUES(:org,:project,:connection,:selector) RETURNING id""",
            **body.model_dump(),
        ).id
        w.audit("simulation.select", result, selector=body.selector)
        w.bump()
    return receipt(w, route, key, body, result)


@router.get(P + "/sources", response_model=Collection)
def sources(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "project.read")
    return {
        "items": w.rows("""SELECT s.id,s.connection,s.selector,c.provider,c.scenario,s.last_ok,s.error
        FROM scopes s JOIN connections c ON c.org=s.org AND c.id=s.connection
        WHERE s.org=:org AND s.project=:project AND c.active ORDER BY c.provider""")
    }


@router.get(P + "/sources/{scope}/preview")
def preview(w: Access, org: UUID, project: UUID, scope: UUID) -> Replay:
    w.authorize(org, project, "sources.select")
    row = w.required(
        """SELECT c.provider,c.scenario,s.selector FROM scopes s JOIN connections c
        ON c.org=s.org AND c.id=s.connection WHERE s.id=:scope AND s.org=:org
        AND s.project=:project AND c.active""",
        scope=scope,
    )
    if SELECTORS[row.provider] != row.selector:
        raise HTTPException(403, "Scope unavailable")
    try:
        scenario = load(row.scenario)
        scenario.steps = [s for s in scenario.steps if s.provider == row.provider]
        return run(scenario)
    except Invalid as exc:
        raise HTTPException(503, "Simulation unavailable") from exc
