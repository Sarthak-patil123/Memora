"""One bounded graph. Only opaque references and control flags enter LangGraph."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict
from uuid import UUID, uuid4

from sqlalchemy import Connection, Engine, RowMapping

from app.access.service import Workspace
from app.assistant.answer import UNCERTAIN, Answer, Claim, grounded, validate
from app.assistant.service import complete
from app.core.telemetry import stage
from app.investigation.tools import Denied, ReadTools, Request, project, route
from app.search.encoder import TOKEN

Locate = Callable[[Connection, UUID], tuple[Workspace, RowMapping] | None]


@dataclass(frozen=True)
class Budget:
    deadline: datetime
    step: int = 0
    calls: int = 0
    tokens: int = 0

    def stop(self, now: datetime) -> str | None:
        if now >= self.deadline:
            return "expired"
        if self.step >= 4 or self.calls >= 6 or self.tokens + 1100 > 6000:
            return "limit"
        return None


class State(TypedDict, total=False):
    next: str
    reason: str
    ticket: UUID
    saved: bool


def initialize(w: Workspace, job: UUID) -> bool:
    question = w.required(
        "SELECT body FROM messages WHERE job=:id AND role='question'", id=job
    ).body["question"]
    if route(question) is None:
        return False
    w.write(
        """INSERT INTO checkpoints(org,project,actor,job,tokens)
    VALUES(:org,:project,:actor,:job,:tokens) ON CONFLICT(job) DO NOTHING""",
        job=job,
        tokens=len(TOKEN.findall(question)),
    )
    return True


def checkpoint(w: Workspace, job: UUID) -> RowMapping:
    return w.required(
        """SELECT c.*,clock_timestamp() AS instant,m.body FROM checkpoints c
    JOIN messages m ON m.job=c.job AND m.role='question' WHERE c.job=:id FOR UPDATE OF c""",
        id=job,
    )


def scope(w: Workspace, c: RowMapping) -> ReadTools:
    at = c.body.get("as_of")
    return ReadTools(w, datetime.fromisoformat(at) if at else c.started)


def reconstruct(tools: ReadTools, c: RowMapping) -> Answer:
    root = route(c.body["question"])
    if not root or len(c.seen) < 2:
        raise Denied
    expected: UUID | None = tools.root(root)
    claims: list[Claim] = []
    supported: list[Claim] = []
    for i, entity in enumerate(c.seen):
        if entity != expected or entity not in tools.allowed:
            raise Denied
        result = project(
            [r for r in tools.rows if r.entity == entity],
            "history" if i else "dependencies",
        )
        claims.extend(result.claims)
        key = next(r.stable_key for r in tools.rows if r.entity == entity)
        supported.extend(grounded(list(result.claims), tools.sources, key).claims)
        expected = result.next_id
    ids = {ref for claim in claims for ref in claim.citation_ids}
    if (
        ids != set(map(str, c.refs))
        or len(ids) > 8
        or sum(len(TOKEN.findall(tools.sources[ref].excerpt)) for ref in ids) > 3500
    ):
        raise Denied
    # Reconstruct only typed statements from the reauthorized references.
    result_answer = validate(claims, supported, set(tools.sources))
    if result_answer.claims:
        result_answer.subject = root
        if not all(
            claim.label == "confirmed"
            and claim.text.lower().endswith((" · done", " · closed", " · resolved"))
            for claim in claims
            if " · status · " in claim.text
        ):
            result_answer.gaps = [UNCERTAIN]
    return result_answer


def run(engine: Engine, job: UUID, fence: int, locate: Locate) -> bool:
    from langgraph.graph import END, START, StateGraph
    from langsmith import tracing_context

    def checked(db: Connection) -> tuple[Workspace, RowMapping] | None:
        found = locate(db, job)
        if not found:
            return None
        w, row = found
        if (
            row.kind != "ask"
            or row.state != "running"
            or row.fence != fence
            or row.expired
        ):
            return None
        w.authorize(row.org, row.project, "tasks.read", lock=True)
        return w, row

    def guard(state: State) -> State:
        with engine.begin() as db:
            found = checked(db)
            if not found:
                return {"next": "end"}
            w, _ = found
            c = checkpoint(w, job)
            if (
                c.step >= 2
                and not c.pending
                and c.instant < c.deadline
                and "ticket" not in state
                and (
                    "chain" not in c.body["question"].lower()
                    or not any(
                        r.entity == c.seen[-1]
                        and r.id in c.refs
                        and r.field == "depends_on"
                        for r in scope(w, c).rows
                    )
                )
            ):
                return {"next": "validate"}
            reason = Budget(c.deadline, c.step, c.calls, c.tokens).stop(c.instant)
            if reason:
                return {"next": "stop", "reason": reason}
            if c.pending and c.fence == fence and state.get("ticket") != c.pending:
                return {"next": "end"}
            if c.pending and c.retries:
                return {"next": "stop", "reason": "retry_limit"}
            ticket = uuid4()
            w.write(
                """UPDATE checkpoints SET calls=calls+1,tokens=tokens+1100,pending=:ticket,
            retries=retries+:retry,fence=:fence WHERE job=:job""",
                ticket=ticket,
                retry=int(bool(c.pending)),
                fence=fence,
                job=job,
            )
            return {"next": "read", "ticket": ticket}

    def read(state: State) -> State:
        try:
            with engine.begin() as db:
                found = checked(db)
                if not found:
                    return {"next": "end"}
                w, _ = found
                c = checkpoint(w, job)
                if c.pending != state["ticket"]:
                    return {"next": "end"}
                if c.instant >= c.deadline:
                    return {"next": "stop", "reason": "expired"}
                tools = scope(w, c)
                if not set(map(str, c.refs)) <= tools.sources.keys():
                    raise Denied
                key = route(c.body["question"])
                if not key:
                    raise Denied
                entity = tools.root(key)
                if c.step:
                    targets = {
                        r.target
                        for r in tools.rows
                        if r.entity == c.seen[-1]
                        and r.id in c.refs
                        and r.field == "depends_on"
                    }
                    if len(targets) != 1:
                        raise Denied
                    entity = next(iter(targets))
                if entity in c.seen:
                    return {"next": "stop", "reason": "repeated"}
                request = Request(
                    entity=entity, tool="history" if c.step else "dependencies"
                )
                with stage("tool"):
                    result = tools.invoke(request)
                refs = set(c.refs) | {
                    UUID(i) for claim in result.claims for i in claim.citation_ids
                }
                if len(refs) > 8:
                    raise Denied
                w.write(
                    """UPDATE checkpoints SET step=step+1,seen=array_append(seen,:entity),
                refs=:refs,pending=NULL WHERE job=:job""",
                    job=job,
                    entity=entity,
                    refs=sorted(refs),
                )
                chain = "chain" in c.body["question"].lower()
                return {
                    "next": "validate"
                    if result.terminal or (c.step and not chain)
                    else "guard"
                }
        except Denied:
            return {"next": "stop", "reason": "unavailable"}
        except TimeoutError:
            return {"next": "guard"}

    def finish(state: State) -> State:
        with engine.begin() as db:
            found = checked(db)
            if not found:
                return {"saved": False}
            w, row = found
            c = checkpoint(w, job)
            reason = state.get("reason")
            result = Answer(gaps=[UNCERTAIN])
            if not reason and c.instant < c.deadline:
                try:
                    result = reconstruct(scope(w, c), c)
                except Denied:
                    reason = "unavailable"
            if w.required(
                "SELECT clock_timestamp()>=:deadline AS expired", deadline=c.deadline
            ).expired:
                reason = "expired"
                result = Answer(gaps=[UNCERTAIN])
            w.audit(
                "investigation.stop",
                job,
                steps=c.step,
                calls=c.calls,
                reason=reason or "validated",
            )
            return {"saved": complete(w, row, result)}

    graph = StateGraph(State)
    graph.add_node("route", lambda state: {"next": "guard"})
    graph.add_node("guard", guard)
    graph.add_node("read", read)
    graph.add_node("validate", finish)
    graph.add_node("stop", finish)
    graph.add_edge(START, "route")
    graph.add_edge("route", "guard")
    for name in ("guard", "read"):
        graph.add_conditional_edges(
            name,
            lambda state: state["next"],
            {
                "guard": "guard",
                "read": "read",
                "validate": "validate",
                "stop": "stop",
                "end": END,
            },
        )
    graph.add_edge("validate", END)
    graph.add_edge("stop", END)
    with tracing_context(enabled=False):
        output = graph.compile().invoke(
            {"next": "guard"}, config={"recursion_limit": 18}
        )
    return bool(output.get("saved"))
