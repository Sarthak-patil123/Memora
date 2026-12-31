import json
from datetime import datetime
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Connection, RowMapping, text

from app.core.telemetry import stage


def missing() -> HTTPException:
    return HTTPException(404, "Workspace unavailable")


class Workspace:
    """One verified principal and one transaction per operation."""

    def __init__(self, db: Connection, actor: UUID, trace: str):
        self.db = db
        self.actor = actor
        self.trace = trace
        self.bind(None, None)

    def bind(self, org: UUID | None, project: UUID | None) -> None:
        self.org = org
        self.project = project
        self.db.execute(
            text("""SELECT set_config('memora.actor',:actor,true),
            set_config('memora.org',:org,true),set_config('memora.project',:project,true)"""),
            {
                "actor": str(self.actor),
                "org": str(org or ""),
                "project": str(project or ""),
            },
        )

    @stage("query")
    def rows(self, sql: str, **params: Any) -> list[RowMapping]:
        return list(
            self.db.execute(
                text(sql),
                {
                    "actor": self.actor,
                    "org": self.org,
                    "project": self.project,
                    **params,
                },
            ).mappings()
        )

    def required(self, sql: str, **params: Any) -> RowMapping:
        rows = self.rows(sql, **params)
        if not rows:
            raise missing()
        return rows[0]

    @stage("query")
    def write(self, sql: str, **params: Any) -> None:
        self.db.execute(
            text(sql),
            {"actor": self.actor, "org": self.org, "project": self.project, **params},
        )

    def audit(self, action: str, target: UUID, **details: Any) -> None:
        self.write(
            """INSERT INTO audit(org,project,actor,action,resource,details,trace)
          VALUES(:org,:project,:actor,:action,:target,CAST(:details AS jsonb),:trace)""",
            action=action,
            target=target,
            details=json.dumps(details),
            trace=self.trace,
        )

    def authorize(
        self,
        org: UUID,
        project: UUID | None = None,
        action: str | None = None,
        *,
        lock: bool = False,
    ) -> RowMapping:
        self.bind(org, project)
        # Keep the checked policy stable until the protected read or write finishes.
        clause = "FOR UPDATE" if lock else "FOR SHARE"
        self.required(f"SELECT id FROM orgs WHERE id=:org {clause}")
        member = self.required("""SELECT id,role FROM org_members WHERE org=:org
                AND user_id=:actor AND active""")
        if project:
            member = self.required(
                """SELECT id,role FROM project_members WHERE org=:org
                AND project=:project AND member=:mid AND active""",
                mid=member.id,
            )
        if action:
            allowed = self.rows(
                """SELECT 1 FROM role_permissions WHERE level=:level
                AND role=:role AND action=:action""",
                level="project" if project else "org",
                role=member.role,
                action=action,
            )
            if not allowed and project:
                allowed = self.rows(
                    """SELECT 1 FROM project_grants WHERE org=:org AND project=:project
                    AND member=:mid AND action=:action AND expires>clock_timestamp()""",
                    mid=member.id,
                    action=action,
                )
            if not allowed:
                raise HTTPException(403, "Permission required")
        return member

    def create(
        self, org: UUID | None, key: UUID, name: str, description: str | None
    ) -> dict[str, UUID]:
        route = f"{org}/projects" if org else "orgs"
        fingerprint = sha256(json.dumps([name, description]).encode()).digest()
        if org:
            member = self.authorize(org, action="project.create", lock=True)
        prior = self.rows(
            """SELECT body_hash,result FROM workspace_requests
                    WHERE actor=:actor AND route=:route AND key=:key""",
            route=route,
            key=key,
        )
        if prior:
            if prior[0].body_hash != fingerprint:
                raise HTTPException(409, "Request key already used")
            result = prior[0].result
            self.authorize(org or result, result if org else None)
            return {"id": result}
        result = uuid4()
        if org:
            self.bind(org, result)
            self.write(
                """INSERT INTO projects(org,id,name,description)
                        VALUES(:org,:project,:name,:description)""",
                name=name,
                description=description,
            )
            self.write(
                """INSERT INTO project_members(org,project,member,active,role)
                      VALUES(:org,:project,:mid,true,'owner')""",
                mid=member.id,
            )
        else:
            self.bind(result, None)
            self.write("INSERT INTO orgs(id,name) VALUES(:org,:name)", name=name)
            self.write("""INSERT INTO org_members(org,user_id,active,role)
                       VALUES(:org,:actor,true,'admin')""")
        self.write(
            """INSERT INTO workspace_requests(actor,route,key,body_hash,result)
            VALUES(:actor,:route,:key,:hash,:result)""",
            route=route,
            key=key,
            hash=fingerprint,
            result=result,
        )
        self.audit("project.create" if org else "org.create", result)
        return {"id": result}

    def members(self, org: UUID, project: UUID | None) -> list[RowMapping]:
        self.authorize(org, project, "members.manage")
        if not project:
            return self.rows("""SELECT user_id,role,active,lock_version AS version
                      FROM org_members WHERE org=:org ORDER BY user_id""")
        return self.rows("""SELECT m.user_id,p.role,p.active,p.lock_version AS version,
                    (SELECT expires FROM project_grants g WHERE g.member=p.id
                        AND g.expires>now()) AS delegated_until
                    FROM project_members p JOIN org_members m ON m.id=p.member AND m.org=p.org
                    WHERE p.org=:org AND p.project=:project AND m.active ORDER BY m.user_id""")

    def bump(self) -> None:
        self.write("UPDATE orgs SET epoch=epoch+1 WHERE id=:org")
        if self.project:
            self.write(
                "UPDATE projects SET epoch=epoch+1 WHERE org=:org AND id=:project"
            )

    def edit(
        self,
        org: UUID,
        project: UUID | None,
        user: UUID,
        role: str,
        active: bool,
        version: int,
    ) -> dict[str, int]:
        caller = self.authorize(org, project, "members.manage", lock=True)
        leader = "owner" if project else "admin"
        self.required("SELECT id FROM users WHERE id=:uid AND active", uid=user)
        if project:
            mid = self.required(
                """SELECT id FROM org_members WHERE user_id=:uid
                AND org=:org AND active""",
                uid=user,
            ).id
            where = "org=:org AND project=:project AND member=:target"
            table = "project_members"
        else:
            mid = user
            where = "org=:org AND user_id=:target"
            table = "org_members"
        rows = self.rows(f"SELECT * FROM {table} WHERE {where} FOR UPDATE", target=mid)
        old = rows[0] if rows else None
        if (
            project
            and caller.role != "owner"
            and (user == self.actor or role == "owner" or (old and old.role == "owner"))
        ):
            raise HTTPException(403, "Owner required")
        if version != (old.lock_version if old else 0):
            raise HTTPException(409, "Reload membership")
        if not old and not active:
            raise missing()
        if (
            old
            and old.active
            and old.role == leader
            and (not active or role != leader)
            and not self.rows(
                f"""SELECT id FROM {table} WHERE org=:org AND active
                 AND role=:leader AND id<>:id"""
                + (" AND project=:project" if project else ""),
                leader=leader,
                id=old.id,
            )
        ):
            raise HTTPException(409, "Keep an active leader")
        if old and old.role == role and old.active == active:
            return {"version": version}
        if old and not project and not active:
            if self.rows(
                """SELECT id FROM project_members WHERE org=:org AND member=:mid
                        AND role='owner' AND active""",
                mid=old.id,
            ):
                raise HTTPException(409, "Transfer project ownership first")
            self.write(
                """DELETE FROM project_grants WHERE org=:org AND member IN
                (SELECT id FROM project_members WHERE member=:mid AND org=:org)""",
                mid=old.id,
            )
            self.write(
                """UPDATE project_members SET active=false,lock_version=lock_version+1
                WHERE org=:org AND member=:mid AND active""",
                mid=old.id,
            )
        if old:
            if project:
                self.write("DELETE FROM project_grants WHERE member=:id", id=old.id)
            self.write(
                f"UPDATE {table} SET active=:active,role=:role,lock_version=lock_version+1 WHERE {where}",
                target=mid,
                role=role,
                active=active,
            )
        elif project:
            self.write(
                """INSERT INTO project_members(org,project,member,active,role,lock_version)
                VALUES(:org,:project,:mid,true,:role,1)""",
                mid=mid,
                role=role,
            )
        else:
            self.write(
                """INSERT INTO org_members(org,user_id,active,role,lock_version)
                VALUES(:org,:uid,true,:role,1)""",
                uid=user,
                role=role,
            )
        self.bump()
        self.audit("membership.update", user, role=role, active=active)
        return {"version": version + 1}

    def delegate(
        self,
        org: UUID,
        project: UUID,
        user: UUID,
        expires: datetime | None,
        version: int,
    ) -> None:
        self.authorize(org, project, "grants.manage", lock=True)
        target = self.required(
            """SELECT p.id,p.lock_version FROM project_members p
           JOIN org_members m ON m.id=p.member AND m.org=p.org
           WHERE p.project=:project AND p.org=:org AND p.active AND m.active
           AND m.user_id=:uid AND p.role='member' FOR UPDATE OF p""",
            uid=user,
        )
        if version != target.lock_version:
            raise HTTPException(409, "Reload membership")
        self.write("DELETE FROM project_grants WHERE member=:mid", mid=target.id)
        if expires:
            self.write(
                """INSERT INTO project_grants(org,project,member,action,expires)
                      VALUES(:org,:project,:mid,'members.manage',:expires)""",
                mid=target.id,
                expires=expires,
            )
        self.write(
            "UPDATE project_members SET lock_version=lock_version+1 WHERE id=:mid",
            mid=target.id,
        )
        self.bump()
        self.audit(
            "membership.delegate",
            user,
            expires=expires.isoformat() if expires else None,
        )
