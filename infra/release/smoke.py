"""Operator-side probe for the isolated S03 tenant on the loopback TLS proxy."""

import os
import ssl
import sys
import time
from pathlib import Path
from uuid import UUID

import httpx

ORIGIN = "https://localhost:8443"


def smoke(client: httpx.Client) -> None:
    def check(response: httpx.Response, expected: int = 200) -> httpx.Response:
        if response.status_code != expected:
            raise ValueError
        return response

    if check(client.get("/ready")).json() != {"status": "ready"}:
        raise ValueError
    org, project, source, key = (
        UUID(os.environ["SMOKE_" + field])
        for field in ("ORG", "PROJECT", "SOURCE", "KEY")
    )
    base = f"/api/v1/orgs/{org}/projects/{project}"
    check(client.get(base + "/tasks"), 401)
    auth = "/api/v1/auth"
    credentials = {
        "email": os.environ["SMOKE_EMAIL"],
        "password": Path(os.environ["SMOKE_PASSWORD_FILE"]).read_text().rstrip("\r\n"),
    }
    login = check(client.post(auth + "/login", json=credentials))
    try:
        client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
        job = check(
            client.post(
                base + "/syncs",
                headers={"Idempotency-Key": str(key)},
                json={"source": str(source), "mode": "full"},
            ),
            202,
        )
        jid = UUID(job.json()["id"])
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            result = check(client.get(f"{base}/jobs/{jid}")).json()
            if result["id"] != str(jid):
                raise ValueError
            if result["state"] == "succeeded":
                tasks = check(client.get(base + "/tasks")).json()["items"]
                if any(
                    t["source"] == str(source)
                    and t["title"] == "Verify payment integration"
                    for t in tasks
                ):
                    return
                raise ValueError
            if result["state"] in {"failed", "cancelled"}:
                raise ValueError
            time.sleep(1)
        raise TimeoutError
    finally:
        nonce = check(client.get(auth + "/csrf")).json()["nonce"]
        check(client.post(auth + "/logout", headers={"X-CSRF-Token": nonce}), 204)


if __name__ == "__main__":
    try:
        with httpx.Client(
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
            trust_env=False,
            verify=ssl.create_default_context(cafile=os.environ["SMOKE_CA"]),
        ) as client:
            smoke(client)
    except Exception:  # noqa: BLE001 - prevent private output
        sys.exit("Smoke failed. Keep staging isolated.")
    print("Synthetic import verified.")
