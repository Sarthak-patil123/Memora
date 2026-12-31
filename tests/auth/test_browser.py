"""Run with a local Chromium installation. No external mail or identity services."""

import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import fakeredis
import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import create_app


@pytest.fixture
def browser_cache(broker_tools, monkeypatch):
    if os.getenv("RUN_BROKER_TESTS") == "1" and not os.getenv("TEST_REDIS_URL"):
        broker, _, _ = broker_tools
        with broker() as (url, _):
            monkeypatch.setenv("TEST_REDIS_URL", url)
            yield
    else:
        yield


@pytest.fixture
def web(databases, tmp_path, monkeypatch, browser_cache):
    root = Path(__file__).resolve().parents[2]
    with socket.socket() as web_socket:
        web_socket.bind(("127.0.0.1", 0))
        port = web_socket.getsockname()[1]
    origin = f"https://127.0.0.1:{port}"
    monkeypatch.setenv("DATABASE_URL", databases[1])
    monkeypatch.setenv("AUTH_DATABASE_URL", databases[2])
    monkeypatch.setenv("ACCESS_DATABASE_URL", databases[3])
    monkeypatch.setenv("BROWSER_ORIGIN", origin)
    monkeypatch.setenv("MAILBOX", str(tmp_path))
    monkeypatch.setenv("REDIS_URL", os.getenv("TEST_REDIS_URL", "redis://localhost"))
    if not os.getenv("TEST_REDIS_URL"):
        monkeypatch.setattr("app.auth.service.Redis", fakeredis.FakeRedis)
    server = uvicorn.Server(uvicorn.Config(create_app(), log_level="warning"))
    with socket.socket() as api_socket:
        api_socket.bind(("127.0.0.1", 0))
        api_port = api_socket.getsockname()[1]
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [api_socket]}, daemon=True
        )
        thread.start()
        try:
            with subprocess.Popen(
                [
                    "node",
                    "node_modules/vite/bin/vite.js",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=root / "frontend",
                env={
                    "PATH": os.environ["PATH"],
                    "SystemRoot": os.getenv("SystemRoot", ""),
                    "API_ORIGIN": f"http://127.0.0.1:{api_port}",
                },
            ) as vite:
                try:
                    for _ in range(150):
                        if server.started and vite.poll() is None:
                            try:
                                with socket.create_connection(
                                    ("127.0.0.1", port), timeout=0.2
                                ):
                                    break
                            except OSError:
                                pass
                        time.sleep(0.1)
                    else:
                        pytest.fail("Development servers failed to start")
                    yield origin
                finally:
                    vite.terminate()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def check_workspace_controls(page, web, admin):
    from urllib.parse import parse_qs, urlsplit

    from sqlalchemy import text

    href = page.get_by_role("link", name="Open project").get_attribute("href")
    project = parse_qs(urlsplit(href).query)["project"][0]

    def set_role(role):
        with admin.begin() as db:
            assert (
                db.execute(
                    text("UPDATE project_members SET role=:role WHERE project=:p"),
                    {"role": role, "p": project},
                ).rowcount
                == 1
            )
            db.execute(
                text("UPDATE projects SET epoch=epoch+1 WHERE id=:p"), {"p": project}
            )

    try:
        for role in ["member", "incoming", "reviewer", "owner"]:
            set_role(role)
            page.goto(web + href)
            expect(page.get_by_role("heading", name="Greenhouse")).to_be_visible()
            expect(page.get_by_role("link", name="Background jobs")).to_be_visible()
            for label in ["Responsibilities", "Ask", "Handovers", "Search evidence"]:
                expect(page.get_by_role("link", name=label, exact=True)).to_have_count(
                    int(role in ("owner", "member"))
                )
            expect(page.get_by_role("link", name="Candidate review")).to_have_count(
                int(role == "owner")
            )
            expect(page.get_by_text("Project members", exact=True)).to_have_count(
                int(role == "owner")
            )
        page.route(
            "**/api/v1/orgs/*/projects/*/overview",
            lambda route: route.fulfill(
                status=503, json={"detail": "Service unavailable"}
            ),
        )
        page.reload()
        expect(page.get_by_role("alert")).to_be_visible()
        expect(page.get_by_text("Spring planning")).to_have_count(0)
        page.unroute("**/api/v1/orgs/*/projects/*/overview")
    finally:
        set_role("owner")
    page.goto(web + "/projects")
    expect(page.get_by_text("Spring planning")).to_be_visible()


def test_browser_session(web, tmp_path, databases, broker_tools, admin):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("CHROME_CHANNEL"))
        try:
            page = browser.new_page(ignore_https_errors=True)
            page.goto(web + "/register")
            page.get_by_label("Email", exact=True).fill("browser@example.org")
            password = "An example password for a browser test"
            page.get_by_label("New password", exact=False).fill(password)
            page.get_by_role("button", name="Create an account").click()
            expect(page.get_by_label("One-time code")).to_be_visible()
            code = next(tmp_path.glob("verify-*")).read_text().splitlines()[-1]
            page.get_by_label("One-time code").fill(code)
            page.get_by_role("button", name="Verify your email").click()
            page.get_by_label("Email", exact=True).fill("browser@example.org")
            page.get_by_label("Password", exact=True).fill(password)
            page.get_by_role("button", name="Sign in", exact=True).click()
            expect(page.get_by_text("This browser")).to_be_visible()
            page.reload()
            expect(page.get_by_text("This browser")).to_be_visible()
            page.get_by_text("Open projects", exact=False).click()
            page.get_by_label("New organization").fill("Orchard")
            page.get_by_role("button", name="Create organization").click()
            page.get_by_label("New project").fill("Greenhouse")
            page.get_by_label("Description").fill("Spring planning")
            page.get_by_role("button", name="Create project").click()
            expect(page.get_by_role("heading", name="Greenhouse")).to_be_visible()
            page.reload()
            expect(page.get_by_text("Spring planning")).to_be_visible()
            check_workspace_controls(page, web, admin)
            page.get_by_label("New project").fill("Orchids")
            page.get_by_role("button", name="Create project").click()
            expect(page.get_by_role("heading", name="Orchids")).to_be_visible()
            page.get_by_label("Project", exact=True).select_option(label="Greenhouse")
            expect(page.get_by_text("Spring planning")).to_be_visible()
            page.get_by_label("New organization").fill("Second workspace")
            page.get_by_role("button", name="Create organization").click()
            expect(
                page.get_by_text("No projects available to you yet.")
            ).to_be_visible()
            page.get_by_label("Organization", exact=True).select_option(label="Orchard")
            expect(page.get_by_text("Spring planning")).to_be_visible()
            page.get_by_role("link", name="Integrations").click()
            page.get_by_role("button", name="Connect Jira Cloud").click()
            page.get_by_role("button", name="Select Jira · Payments").click()
            page.get_by_role("button", name="Preview Jira Cloud").click()
            expect(page.get_by_text("Replay preview")).to_be_visible()
            page.reload()
            expect(page.get_by_text("Scenario S03 · Not synchronized")).to_be_visible()
            if os.getenv("RUN_BROKER_TESTS") == "1":
                from app.core.db import build_engine
                from app.workers.dispatch import dispatch

                broker, running_worker, _ = broker_tools
                dispatcher = build_engine(databases[4])
                with (
                    broker() as (url, producer),
                    running_worker(url, databases[3], tmp_path, "normal"),
                ):
                    from app.workers.dispatch import deliver

                    def publish(jid):
                        deliver(producer, jid)

                    for _ in range(2):
                        with page.expect_response(
                            lambda r: r.url.endswith("/syncs")
                        ) as result:
                            page.get_by_role("button", name="Import Jira Cloud").click()
                        assert result.value.status == 202
                        deadline = time.monotonic() + 30
                        while not page.get_by_text(
                            "Import succeeded", exact=True
                        ).is_visible():
                            assert time.monotonic() < deadline, page.locator(
                                "main [role=status],main [role=alert]"
                            ).all_text_contents()
                            dispatch(dispatcher, publish)
                            page.wait_for_timeout(150)
                        expect(page.locator("[data-task]")).to_have_count(2)
                        task = page.locator("[data-task]").filter(
                            has_text="Verify payment integration"
                        )
                        expect(task).to_contain_text("1 revision")
                        if not _:
                            first = task.get_attribute("data-task")
                            assert first
                        else:
                            assert task.get_attribute("data-task") == first
                        page.reload()
                    original = page.url
                    page.get_by_role("link", name="Candidate review").click()
                    with page.expect_response(
                        lambda r: r.url.endswith("/extractions")
                    ) as result:
                        page.get_by_role("button", name="Extract PAY-1").click()
                    assert result.value.status == 202
                    deadline = time.monotonic() + 25
                    while not page.get_by_text("PAY-1 · task proposal").is_visible():
                        assert time.monotonic() < deadline, page.locator(
                            "main [role=status],main [role=alert]"
                        ).all_text_contents()
                        dispatch(dispatcher, publish)
                        page.wait_for_timeout(150)
                    expect(page.locator("q")).to_have_text(
                        "Confirm gateway keys before release."
                    )
                    page.reload()
                    expect(page.locator("q")).to_have_count(1)
                    page.goto(original)
                    page.get_by_role("link", name="Knowledge timeline").click()
                    expect(
                        page.get_by_text("status · Blocked · confirmed")
                    ).to_be_visible()
                    page.get_by_role("button", name="Responsibilities").click()
                    expect(page.get_by_text("Depends on PAY-2")).to_be_visible()
                    page.get_by_role("button", name="Freshness").click()
                    expect(page.get_by_text("Knowledge refreshed")).to_be_visible()
                    page.get_by_role("button", name="Reviews").click()
                    expect(page.get_by_text("No assigned reviews.")).to_be_visible()
                    page.get_by_role("link", name="Search evidence").click()
                    page.get_by_label("Search project records").fill("PAY-1")
                    page.get_by_role("button", name="Search", exact=True).click()
                    expect(
                        page.get_by_role("heading", name="PAY-1", exact=True)
                    ).to_be_visible()
                    page.get_by_text("Manage search index").click()
                    page.get_by_role("button", name="Build shadow index").click()
                    page.get_by_role("button", name="Compare results").click()
                    expect(
                        page.get_by_role("heading", name="PAY-1", exact=True)
                    ).to_have_count(2)
                    with page.expect_response(
                        lambda r: r.url.endswith("/search/activate")
                    ) as switched:
                        page.get_by_role(
                            "button", name="Activate selected index"
                        ).click()
                    assert switched.value.status == 200
                    page.get_by_role("link", name="Ask", exact=True).click()
                    ask_url = page.url
                    page.get_by_label("Conversation title").fill("Release check")
                    page.get_by_role("button", name="New conversation").click()
                    for question, expected in [
                        (
                            "Is PAY-1 resolved?",
                            "Resolution is not confirmed in the available records.",
                        ),
                        ("When?", "Recorded on"),
                        (
                            "What is the status of PAY-1's dependency?",
                            "PAY-2 · status · In Progress",
                        ),
                    ]:
                        page.get_by_label("Question", exact=True).fill(question)
                        with page.expect_response(
                            lambda r: (
                                r.url.endswith("/messages")
                                and r.request.method == "POST"
                            )
                        ) as sent:
                            page.get_by_role("button", name="Ask", exact=True).click()
                        assert sent.value.status == 202
                        deadline = time.monotonic() + 25
                        while not page.get_by_text(expected).first.is_visible():
                            assert time.monotonic() < deadline
                            dispatch(dispatcher, publish)
                            page.wait_for_timeout(150)
                    expect(
                        page.get_by_text("Read-only investigation · 2 steps · 2 calls")
                    ).to_be_visible()
                    page.reload()
                    page.locator("summary").first.click()
                    expect(page.locator("blockquote").first).to_have_text("Blocked")
                    link = page.get_by_role("link", name="View timeline evidence").first
                    fragment = link.get_attribute("href").split("#")[1]
                    link.click()
                    target = page.locator("section#" + fragment)
                    expect(target).to_be_visible()
                    expect(target).to_have_attribute("aria-current", "location")
                    expect(target.locator("blockquote")).to_have_text("Blocked")
                    page.goto(ask_url.replace("/ask?", "/handovers?"))
                    page.get_by_label("Starts", exact=True).fill("2027-01-04")
                    page.get_by_label("Ends", exact=True).fill("2027-01-11")
                    page.get_by_role("button", name="Preview responsibilities").click()
                    expect(
                        page.get_by_role("heading", name="Scope preview")
                    ).to_be_visible()
                    with page.expect_response(
                        lambda r: r.url.endswith("/draft")
                    ) as draft:
                        page.get_by_role("button", name="Generate draft").click()
                    assert draft.value.status == 202
                    deadline = time.monotonic() + 25
                    while not page.get_by_label("Reviewer note").is_visible():
                        assert time.monotonic() < deadline
                        dispatch(dispatcher, publish)
                        page.wait_for_timeout(200)
                    page.get_by_label("Reviewer note").fill("Verify the deadline")
                    page.get_by_label("Reason", exact=True).fill("Review requested")
                    page.get_by_role("button", name="Save new version").click()
                    expect(
                        page.get_by_role("heading", name="Review version 2")
                    ).to_be_visible()
                    page.get_by_role(
                        "button", name="Approve with uncertainties"
                    ).click()
                    expect(
                        page.get_by_role("heading", name="Version 2 \u00b7 approved")
                    ).to_be_visible()
                    expect(page.get_by_role("button", name="Publish to")).to_have_count(
                        0
                    )

                    def keyboard_check(control):
                        control.focus()
                        expect(control).to_be_focused()
                        page.keyboard.press("Tab")
                        page.keyboard.press("Shift+Tab")
                        expect(control).to_be_focused()
                        assert control.evaluate(
                            "e=>getComputedStyle(e).outlineStyle!=='none'"
                        )
                        assert page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        )

                    for width in (360, 1280):
                        page.set_viewport_size({"width": width, "height": 850})
                        page.goto(web + "/projects")
                        expect(
                            page.get_by_role("heading", name="Greenhouse")
                        ).to_be_visible()
                        keyboard_check(page.get_by_label("Organization", exact=True))
                        page.get_by_role("link", name="Open project").focus()
                        page.keyboard.press("Enter")
                        item = page.locator("button.event").first
                        expect(item).to_be_visible()
                        keyboard_check(item)
                        page.keyboard.press("Enter")
                        expect(page.get_by_role("dialog")).to_be_visible()
                        page.keyboard.press("Escape")
                        expect(item).to_be_focused()
                        page.get_by_role(
                            "link", name="Responsibilities", exact=True
                        ).click()
                        expect(page.get_by_text("Depends on PAY-2")).to_be_visible()
                        keyboard_check(page.get_by_label("Project member"))
                        page.goto(ask_url.replace("/ask?", "/handovers?"))
                        page.get_by_text("New transition", exact=True).focus()
                        page.keyboard.press("Enter")
                        keyboard_check(page.get_by_label("Transition type"))
                        saved = page.get_by_role(
                            "button", name="temporary", exact=False
                        ).first
                        saved.focus()
                        page.keyboard.press("Enter")
                        expect(
                            page.get_by_role("heading", name="Review version 2")
                        ).to_be_visible()
                        keyboard_check(page.get_by_label("Reviewer note"))
                        page.goto(ask_url)
                        expect(
                            page.get_by_label("Question", exact=True)
                        ).to_be_visible()
                        keyboard_check(page.get_by_label("Question", exact=True))
                    page.goto(original)
                dispatcher.dispose()
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="Disconnect Jira Cloud").click()
            expect(page.get_by_text("No sources selected yet.")).to_be_visible()
            if os.getenv("RUN_BROKER_TESTS") == "1":
                page.goto(ask_url)
                expect(page.get_by_label("Question", exact=True)).to_be_visible()
                expect(page.locator("article")).to_have_count(0)
            page.get_by_role("link", name="Projects").click()
            page.get_by_role("link", name="Background jobs").click()
            page.get_by_role("button", name="Run probe").click()
            expect(page.locator("article span.queued")).to_be_visible()
            expect(page.get_by_role("heading", name="Operations")).to_be_visible()
            page.get_by_role("button", name="Trace job").first.click()
            expect(page.get_by_text("Delivery 1", exact=False).first).to_be_visible()
            from sqlalchemy import text

            with admin.begin() as db:
                db.execute(
                    text("""UPDATE outbox SET due=now()-interval '301 seconds'
                WHERE job IN(SELECT j.id FROM jobs j JOIN projects p ON j.project=p.id WHERE p.name='Greenhouse' AND j.kind='probe' AND j.state='queued')""")
                )
            page.reload()
            expect(page.get_by_text("Publication is over", exact=False)).to_be_visible()
            page.get_by_role("button", name="Cancel", exact=True).click()
            expect(page.get_by_role("button", name="Replay")).to_be_visible()
            expect(page.get_by_text("Publication is over", exact=False)).to_have_count(
                0
            )
            page.get_by_role("link", name="Account").click()
            expect(page.get_by_text("This browser")).to_be_visible()
            page.get_by_role("button", name="Sign out", exact=True).click()
            expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
        finally:
            browser.close()
