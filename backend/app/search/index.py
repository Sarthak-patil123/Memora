"""Only the active generation receives incremental updates."""

from uuid import UUID

from fastapi import HTTPException

from app.access.service import Workspace
from app.search.encoder import active_manifest, embed, features, split

SOURCES = """ FROM records d JOIN revisions r ON r.record=d.id JOIN observations o ON o.revision=r.id AND o.parser=1
JOIN scopes s ON s.id=d.source JOIN connections c ON c.id=s.connection
WHERE d.org=:org AND d.project=:project AND c.active AND s.error IS DISTINCT FROM 'source_revoked'
AND d.kind IN ('issue','comments','turn','message') AND NOT r.deleted
AND NOT (SELECT deleted FROM revisions WHERE record=d.id ORDER BY event_at DESC,digest DESC LIMIT 1)
AND (d.kind='issue' OR r.id=(SELECT id FROM revisions WHERE record=d.id ORDER BY event_at DESC,digest DESC LIMIT 1))
AND (d.kind='issue' OR btrim(o.data->>'text')<>'') """


def active(w: Workspace) -> UUID | None:
    rows = w.rows(
        "SELECT generation FROM search_heads WHERE org=:org AND project=:project"
    )
    return UUID(str(rows[0].generation)) if rows else None


def require(w: Workspace, generation: UUID) -> None:
    g = w.required(
        "SELECT manifest FROM search_generations WHERE id=:gen", gen=generation
    )
    if g.manifest != active_manifest():
        raise HTTPException(503, "Search generation retired")


def populate(w: Workspace, generation: UUID) -> None:
    rows = w.rows(
        "SELECT r.id,o.data,d.kind "
        + SOURCES
        + """
    AND NOT EXISTS (SELECT FROM chunks ch WHERE ch.generation=:gen AND ch.revision=r.id)""",
        gen=generation,
    )
    for row in rows:
        data = row.data
        if row.kind == "issue":
            body = "\n".join(
                str(data[k])
                for k in ("key", "title", "status", "due", "text")
                if data.get(k)
            )
        else:
            body = data.get("text", "")
        manifest = active_manifest()
        for ordinal, (start, stop) in enumerate(split(body)):
            part = body[start:stop]
            vector = embed(part)
            w.write(
                """WITH inserted AS (
            INSERT INTO chunks(org,project,generation,revision,ordinal,start_pos,stop_pos,body,issue,features)
            VALUES(:org,:project,:gen,:rev,:ordinal,:start,:stop,:body,:issue,CAST(:features AS text[])) RETURNING id)
            INSERT INTO embeddings(org,project,generation,chunk,manifest,embedding)
            SELECT :org,:project,:gen,id,:manifest,CAST(:embedding AS real[]) FROM inserted""",
                gen=generation,
                rev=row.id,
                ordinal=ordinal,
                start=start,
                stop=stop,
                body=part,
                features=features(part),
                issue=data.get("key"),
                embedding=vector,
                manifest=manifest,
            )


def build_shadow(w: Workspace) -> UUID:
    manifest = active_manifest()
    gen = UUID(
        str(
            w.required(
                """INSERT INTO search_generations(org,project,manifest)
    VALUES(:org,:project,:manifest) RETURNING id""",
                manifest=manifest,
            ).id
        )
    )
    populate(w, gen)
    w.audit("search.build", gen, manifest=manifest)
    return gen


def activate(w: Workspace, generation: UUID, expected: UUID | None) -> None:
    if active(w) != expected:
        raise HTTPException(409, "Active generation changed")
    require(w, generation)
    if w.rows(
        "SELECT r.id "
        + SOURCES
        + """AND NOT EXISTS (SELECT FROM chunks ch JOIN embeddings e ON e.chunk=ch.id
    WHERE ch.generation=:gen AND ch.revision=r.id AND e.manifest=:m) LIMIT 1""",
        gen=generation,
        m=active_manifest(),
    ):
        raise HTTPException(409, "Stale generation. Rebuild before switching.")
    w.write(
        """INSERT INTO search_heads(org,project,generation) VALUES(:org,:project,:gen)
        ON CONFLICT(org,project) DO UPDATE SET generation=excluded.generation""",
        gen=generation,
    )
    w.audit("search.activate", generation, previous=str(expected))


def update_index(w: Workspace) -> None:
    gen = active(w)
    if gen is None:
        activate(w, build_shadow(w), None)
    else:
        require(w, gen)
        populate(w, gen)
