"""API tests: python -m pytest -q tests/test_api.py"""
from __future__ import annotations

import struct
import warnings
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.app import create_app
from app.config import Settings
from app.routers.auth import parse_cas_response

ROOT = Path(__file__).resolve().parent.parent


def tiny_png() -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + chunk(b"IEND", b""))


def make_settings(tmp_path, **kw) -> Settings:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Settings(db_path=tmp_path / "api.db", media_dir=tmp_path / "media", secret_key="test-secret",
                        dev_login=kw.pop("dev_login", True), public_url="http://api.test",
                        frontend_url="http://front.test", **kw)


@pytest.fixture()
def app(tmp_path):
    return create_app(make_settings(tmp_path))


def login(app, email, net_id=None, first=None, last=None, role=None) -> TestClient:
    c = TestClient(app)
    r = c.post("/auth/dev-login", json={"email": email, "net_id": net_id, "first_name": first, "last_name": last,
                                        "role": role})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture()
def lecture(app):
    """A course with an owner, a TA, two students and one multiple-choice question."""
    prof = login(app, "pat.prof@uconn.edu", "prf00001", "Pat", "Prof", role="instructor")
    course = prof.post("/courses", json={"term": "Spring 2027", "subject": "cse", "catalog": "2050",
                                         "title": "Data Structures"}).json()
    cid = course["id"]
    assert prof.post(f"/courses/{cid}/instructors", json={"identifier": "tas00001", "role": "ta"}).status_code == 201
    r = prof.post(f"/courses/{cid}/roster/paste", json={"text": "ann.able@uconn.edu\nbob.baker@uconn.edu"})
    assert r.json()["enrolled"] == 2
    ann = login(app, "ann.able@uconn.edu", "aab11111", "Ann", "Able")
    bob = login(app, "bob.baker@uconn.edu", "bba22222", "Bob", "Baker")
    ta = login(app, "tas00001@uconn.edu")
    q = prof.post("/questions", json={"type": "mc_single", "body_md": "2+2?",
                                      "options": [{"text_md": "3"}, {"text_md": "4", "is_correct": True}],
                                      "explanation_md": "Arithmetic."}).json()
    return {"prof": prof, "ta": ta, "ann": ann, "bob": bob, "cid": cid, "q": q}


# --- auth ------------------------------------------------------------------------

def test_health_and_login_required(app):
    c = TestClient(app)
    assert c.get("/health").json() == {"ok": True}
    assert c.get("/me").status_code == 401
    assert c.get("/courses").status_code == 401


def test_db_dependency_commits_before_the_response():
    """A client may fetch a row right after creating it, so get_db must commit
    before the response is sent (scope="function", not the FastAPI default)."""
    from app.deps import get_db
    from app.routers import auth, courses, polls, qa, questions, users

    def walk(dependant):
        for sub in dependant.dependencies:
            if sub.call is get_db:
                assert sub.scope == "function", "use Depends(get_db, scope='function')"
            walk(sub)

    for module in (auth, courses, polls, qa, questions, users):
        for route in module.router.routes:
            dependant = getattr(route, "dependant", None)
            if dependant is not None:
                walk(dependant)


def test_dev_login_rules(app):
    c = TestClient(app)
    assert c.post("/auth/dev-login", json={"email": "someone@gmail.com", "net_id": "abc12345"}).status_code == 403
    r = c.post("/auth/dev-login", json={"email": "abc12345@uconn.edu"})
    assert r.json()["net_id"] == "abc12345" and r.json()["role"] == "guest"
    assert c.get("/me").json()["email"] == "abc12345@uconn.edu"
    c.post("/auth/logout")
    assert c.get("/me").status_code == 401


def test_dev_login_disabled_by_default(tmp_path):
    app = create_app(make_settings(tmp_path, dev_login=False))
    assert TestClient(app).post("/auth/dev-login", json={"email": "abc12345@uconn.edu"}).status_code == 404


def test_participation_points_are_fixed_at_one(app):
    prof = login(app, "pat.prof@uconn.edu", "prf00001", "Pat", "Prof", role="instructor")
    body = {"term": "Spring 2027", "subject": "cse", "catalog": "2050", "title": "Data Structures"}
    course = prof.post("/courses", json={**body, "points_participation": 9}).json()
    assert course["points_participation"] == 1

    updated = prof.patch(f"/courses/{course['id']}", json={"points_participation": 9}).json()
    assert updated["points_participation"] == 1


def test_course_term_subject_and_catalog_can_be_changed(app):
    prof = login(app, "pat.prof@uconn.edu", "prf00001", "Pat", "Prof", role="instructor")
    course = prof.post("/courses", json={"term": "Spring 2027", "subject": "cse", "catalog": "2050",
                                         "title": "Data Structures"}).json()

    updated = prof.patch(f"/courses/{course['id']}",
                         json={"term": "Fall 2027", "subject": "opim", "catalog": "3101"}).json()
    assert updated["term"] == "Fall 2027"
    assert updated["subject"] == "OPIM"
    assert updated["catalog"] == "3101"
    assert updated["code"] == "OPIM 3101 (Fall 2027)"


def test_course_identity_change_can_match_another_course(app):
    prof = login(app, "pat.prof@uconn.edu", "prf00001", "Pat", "Prof", role="instructor")
    common = {"term": "Spring 2027", "subject": "CSE", "title": "Data Structures"}
    prof.post("/courses", json={**common, "catalog": "2050"})
    second = prof.post("/courses", json={**common, "catalog": "2100"}).json()

    r = prof.patch(f"/courses/{second['id']}", json={"catalog": "2050"})
    assert r.status_code == 200
    assert r.json()["catalog"] == "2050"


def test_only_instructors_can_change_course_identity(app, lecture):
    ann = lecture["ann"]
    r = ann.patch(f"/courses/{lecture['cid']}", json={"subject": "HACK"})
    assert r.status_code == 403


def test_course_text_size_setting(app, lecture):
    prof, ta, ann, cid = lecture["prof"], lecture["ta"], lecture["ann"], lecture["cid"]
    # Courses start at the normal size (100%) unless one is picked when creating them.
    assert prof.get(f"/courses/{cid}").json()["text_size"] == 100
    body = {"term": "Spring 2027", "subject": "CSE", "catalog": "3100", "title": "Algorithms"}
    created = prof.post("/courses", json={**body, "text_size": 150}).json()
    assert created["text_size"] == 150
    assert prof.post("/courses", json={**body, "catalog": "3101", "text_size": 175}).status_code == 422

    # It can be changed later; everyone sees the value, only staff can change it.
    updated = prof.patch(f"/courses/{cid}", json={"text_size": 200}).json()
    assert updated["text_size"] == 200
    assert updated["title"] == "Data Structures"  # other fields untouched
    assert ann.get(f"/courses/{cid}").json()["text_size"] == 200
    assert ta.patch(f"/courses/{cid}", json={"text_size": 125}).json()["text_size"] == 125
    assert ann.patch(f"/courses/{cid}", json={"text_size": 100}).status_code == 403
    assert prof.patch(f"/courses/{cid}", json={"text_size": 300}).status_code == 422

    # Editing the course details without text_size keeps the chosen size.
    updated = prof.patch(f"/courses/{cid}", json={"title": "Data Structures II"}).json()
    assert updated["text_size"] == 125


def test_cas_login_flow(app):
    c = TestClient(app, follow_redirects=False)
    r = c.get("/auth/login", params={"next": "/courses/1"})
    assert r.status_code == 307 and r.headers["location"].startswith("https://login.uconn.edu/cas/login?service=")
    app.state.cas_validator = lambda settings, ticket: {"net_id": "jos10001", "email": "jonathan.smith@uconn.edu",
                                                        "first_name": "Jonathan", "last_name": "Smith"}
    r = c.get("/auth/cas/callback", params={"ticket": "ST-1"})
    assert r.status_code == 303 and r.headers["location"] == "http://front.test/courses/1"
    assert c.get("/me").json()["net_id"] == "jos10001"


def test_cas_open_redirect_blocked(app):
    c = TestClient(app, follow_redirects=False)
    c.get("/auth/login", params={"next": "//evil.com"})
    app.state.cas_validator = lambda s, t: {"net_id": "jos10001", "email": None}
    assert c.get("/auth/cas/callback", params={"ticket": "x"}).headers["location"] == "http://front.test/"


def test_parse_cas_response():
    ok = """<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas"><cas:authenticationSuccess>
      <cas:user>abc12345</cas:user><cas:attributes><cas:mail>ann.able@uconn.edu</cas:mail>
      <cas:givenName>Ann</cas:givenName><cas:sn>Able</cas:sn></cas:attributes>
      </cas:authenticationSuccess></cas:serviceResponse>"""
    assert parse_cas_response(ok) == {"net_id": "abc12345", "email": "ann.able@uconn.edu",
                                      "first_name": "Ann", "last_name": "Able"}
    no_attrs = """<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas"><cas:authenticationSuccess>
      <cas:user>abc12345</cas:user></cas:authenticationSuccess></cas:serviceResponse>"""
    assert parse_cas_response(no_attrs)["email"] == "abc12345@uconn.edu"
    bad = """<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas">
      <cas:authenticationFailure code="INVALID_TICKET">Ticket not recognized</cas:authenticationFailure>
      </cas:serviceResponse>"""
    with pytest.raises(Exception, match="Ticket not recognized"):
        parse_cas_response(bad)


# --- the lecture flow ------------------------------------------------------------

def test_full_lecture_flow(lecture):
    prof, ann, bob, cid, q = lecture["prof"], lecture["ann"], lecture["bob"], lecture["cid"], lecture["q"]

    # Students see the course, without the join code
    mine = ann.get("/courses").json()
    assert [c["my_role"] for c in mine] == ["student"] and mine[0]["join_code"] is None
    assert prof.get(f"/courses/{cid}").json()["join_code"]

    # Open a poll; today's session is created automatically
    poll = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"]}).json()
    assert poll["status"] == "open" and poll["join_url"] == f"http://front.test/join/{poll['access_code']}"
    assert prof.get(f"/courses/{cid}/sessions").json()[0]["is_auto"] is True

    # QR codes
    svg = prof.get(f"/polls/{poll['id']}/qr.svg")
    assert svg.status_code == 200 and svg.headers["content-type"] == "image/svg+xml" and b"<svg" in svg.content
    assert prof.get(f"/polls/{poll['id']}/qr.png").content.startswith(b"\x89PNG")
    assert ann.get(f"/polls/{poll['id']}/qr.svg").status_code == 403

    # Student finds it by code; answer key hidden
    seen = ann.get(f"/polls/by-code/{poll['access_code'].lower()}").json()
    assert seen["question"]["answer_revealed"] is False
    assert all(o["is_correct"] is None for o in seen["question"]["options"])
    assert seen["question"]["explanation_md"] is None
    wrong, right = [o["id"] for o in seen["question"]["options"]]

    # Answer, get a confirmation (no correctness yet), change answer
    conf = ann.post(f"/polls/{poll['id']}/responses", json={"option_ids": [wrong]}).json()
    assert conf["received"] is True and conf["option_ids"] == [wrong] and conf["is_correct"] is None
    conf = ann.post(f"/polls/{poll['id']}/responses", json={"option_ids": [right]}).json()
    assert conf["option_ids"] == [right]
    bob.post(f"/polls/{poll['id']}/responses", json={"option_ids": [wrong]})
    assert ann.get(f"/polls/{poll['id']}").json()["my_response"]["option_ids"] == [right]

    # Two picks on a single-answer question -> friendly 400
    r = bob.post(f"/polls/{poll['id']}/responses", json={"option_ids": [wrong, right]})
    assert r.status_code == 400 and "exactly one" in r.json()["detail"]

    # Results: instructors yes, students only when shown
    res = prof.get(f"/polls/{poll['id']}/results").json()
    assert res["responses"] == 2 and {o["option_id"]: o["votes"] for o in res["options"]} == {wrong: 1, right: 1}
    assert ann.get(f"/polls/{poll['id']}/results").status_code == 403
    prof.patch(f"/polls/{poll['id']}", json={"show_results": True})
    shared = ann.get(f"/polls/{poll['id']}/results").json()
    assert {o["option_id"]: o["is_correct"] for o in shared["options"]} == {wrong: False, right: True}
    assert len(prof.get(f"/polls/{poll['id']}/responses").json()) == 2

    # Close; late answers refused; history reveals answer and mark
    prof.post(f"/polls/{poll['id']}/close")
    r = bob.post(f"/polls/{poll['id']}/responses", json={"option_ids": [right]})
    assert r.status_code == 400 and "closed" in r.json()["detail"]
    hist = ann.get(f"/courses/{cid}/history").json()
    assert hist[0]["answered"] and hist[0]["poll"]["my_response"]["is_correct"] is True
    assert hist[0]["poll"]["question"]["explanation_md"] == "Arithmetic."
    # Correctness is reported for the student's History stat, but points come only from answering.
    assert ann.get(f"/courses/{cid}/my-participation").json() == {
        "polls": 1, "answered": 1, "correct": 1, "points": 1.0, "points_possible": 1.0,
        "days": 1, "days_answered": 1}

    # Reopen: students only, answers hidden again, late answers accepted, then close again
    assert ann.post(f"/polls/{poll['id']}/reopen").status_code in (403, 404)
    reopened = prof.post(f"/polls/{poll['id']}/reopen").json()
    assert reopened["status"] == "open" and reopened["access_code"] == poll["access_code"]
    assert ann.get(f"/polls/{poll['id']}").json()["question"]["explanation_md"] is None
    assert bob.post(f"/polls/{poll['id']}/responses", json={"option_ids": [right]}).status_code == 200
    assert prof.post(f"/polls/{poll['id']}/reopen").status_code == 400
    prof.post(f"/polls/{poll['id']}/close")

    # Export and log
    csv = prof.get(f"/courses/{cid}/export/participation.csv")
    assert csv.headers["content-type"].startswith("text/csv")
    header, ann_row, bob_row = csv.text.strip().splitlines()
    assert header.startswith("Username,W1-") and header.endswith("-PART")
    assert ann_row == "AAB11111,100" and bob_row == "BBA22222,100"
    sessions = prof.get(f"/courses/{cid}/participation/sessions").json()
    assert len(sessions) == 1 and sessions[0]["column"] == header.split(",")[1]
    assert sessions[0]["exported_at"] is not None  # the download above included it
    only_username = prof.get(f"/courses/{cid}/export/participation.csv", params={"dates": "2000-01-01"})
    assert only_username.text.strip().splitlines()[0] == "Username"
    events = {e["event_type"] for e in prof.get(f"/courses/{cid}/events").json()}
    assert {"poll_open", "response_submit", "response_update", "poll_close", "export_participation"} <= events


def test_participation_export_filters_by_section(lecture):
    prof, ann, cid, q = lecture["prof"], lecture["ann"], lecture["cid"], lecture["q"]
    for ident, section in (("aab11111", "011Lab"), ("bba22222", "012Lab")):
        r = prof.post(f"/courses/{cid}/roster", json={"identifier": ident, "section": section})
        assert r.status_code == 201, r.text

    poll = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"]}).json()
    option = ann.get(f"/polls/by-code/{poll['access_code']}").json()["question"]["options"][0]["id"]
    assert ann.post(f"/polls/{poll['id']}/responses", json={"option_ids": [option]}).status_code == 200
    prof.post(f"/polls/{poll['id']}/close")

    assert prof.get(f"/courses/{cid}/participation/sections").json() == ["011Lab", "012Lab"]

    # Only the requested section's students appear, and matching ignores case.
    csv = prof.get(f"/courses/{cid}/export/participation.csv", params={"section": "011lab"})
    assert csv.status_code == 200
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("Username,W1-") and lines[0].endswith("-PART")
    assert lines[1:] == ["AAB11111,100"]

    # The download only marks that section's dates as exported.
    assert prof.get(f"/courses/{cid}/participation/sessions", params={"section": "011Lab"}).json()[0]["exported_at"]
    assert prof.get(f"/courses/{cid}/participation/sessions", params={"section": "012Lab"}).json()[0]["exported_at"] is None
    assert prof.get(f"/courses/{cid}/participation/sessions").json()[0]["exported_at"] is None


def test_timed_poll_countdown_and_add_time(lecture):
    prof, ann, cid, q = lecture["prof"], lecture["ann"], lecture["cid"], lecture["q"]

    poll = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"], "duration_seconds": 120}).json()
    assert poll["duration_seconds"] == 120 and poll["closes_at"]
    assert 118 <= poll["seconds_remaining"] <= 120

    # Students see the same deadline, without comparing clocks themselves.
    seen = ann.get(f"/polls/{poll['id']}").json()
    assert 118 <= seen["seconds_remaining"] <= 120
    option = seen["question"]["options"][0]["id"]
    assert ann.post(f"/polls/{poll['id']}/responses", json={"option_ids": [option]}).status_code == 200

    # Only an instructor can add time.
    assert ann.post(f"/polls/{poll['id']}/extend", json={"seconds": 60}).status_code == 403
    extended = prof.post(f"/polls/{poll['id']}/extend", json={"seconds": 60}).json()
    assert 178 <= extended["seconds_remaining"] <= 180

    # Adding time to a closed poll opens it again, so late students can answer.
    prof.post(f"/polls/{poll['id']}/close")
    reopened = prof.post(f"/polls/{poll['id']}/extend", json={"seconds": 30}).json()
    assert reopened["status"] == "open" and reopened["closed_at"] is None
    assert 28 <= reopened["seconds_remaining"] <= 30

    # Omitting the duration uses the one-minute default.
    default = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"]}).json()
    assert default["duration_seconds"] == 60
    assert 58 <= default["seconds_remaining"] <= 60

    # An explicit null still means no timer, and that poll cannot be extended.
    plain = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"], "duration_seconds": None}).json()
    assert plain["duration_seconds"] is None and plain["seconds_remaining"] is None
    r = prof.post(f"/polls/{plain['id']}/extend", json={"seconds": 60})
    assert r.status_code == 400 and "no timer" in r.json()["detail"]

    # The duration box is in minutes, so silly values are rejected up front.
    assert prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"], "duration_seconds": 0}).status_code == 422
    assert prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"], "duration_seconds": 1}).status_code == 422


def test_quick_poll_then_add_answer_and_regrade(lecture):
    prof, ann, bob, cid = lecture["prof"], lecture["ann"], lecture["bob"], lecture["cid"]
    poll = prof.post(f"/courses/{cid}/polls/quick", json={
        "type": "mc_single", "body_md": "Typed in lecture", "options": [{"text_md": "A"}, {"text_md": "B"}]}).json()
    assert poll["duration_seconds"] == 60  # quick polls get the one-minute default too
    a, b = [o["id"] for o in poll["question"]["options"]]
    ann.post(f"/polls/{poll['id']}/responses", json={"option_ids": [b]})
    bob.post(f"/polls/{poll['id']}/responses", json={"option_ids": [a]})
    prof.post(f"/polls/{poll['id']}/close")
    qid = poll["question"]["id"]

    # Wording is locked...
    r = prof.patch(f"/questions/{qid}", json={"body_md": "changed"})
    assert r.status_code == 400 and "locked" in r.json()["detail"]
    # ...but the answer can be added, which re-marks everyone
    r = prof.patch(f"/questions/{qid}", json={"correct_option_ids": [b]}).json()
    assert r["responses_regraded"] == 2
    assert ann.get(f"/courses/{cid}/history").json()[0]["poll"]["my_response"]["is_correct"] is True
    # Adding a second correct answer switches students from radios to checkboxes.
    assert prof.patch(f"/questions/{qid}", json={"correct_option_ids": [a, b]}).json()["question"]["type"] == "mc_multi"
    # Editable copy
    copy = prof.post(f"/questions/{qid}/copy").json()
    assert copy["copied_from_id"] == qid and not copy["is_locked"]
    assert prof.patch(f"/questions/{copy['id']}", json={"body_md": "reworded"}).json()["question"]["body_md"] == "reworded"


def test_other_question_types(lecture):
    prof, ann, cid = lecture["prof"], lecture["ann"], lecture["cid"]
    num = prof.post("/questions", json={"type": "numeric", "body_md": "pi?", "numeric_answer": 3.14,
                                        "numeric_tolerance": 0.01}).json()
    text = prof.post("/questions", json={"type": "free_text", "body_md": "LIFO?", "text_answer": "stack"}).json()
    p1 = prof.post(f"/courses/{cid}/polls", json={"question_id": num["id"]}).json()
    p2 = prof.post(f"/courses/{cid}/polls", json={"question_id": text["id"]}).json()
    assert ann.post(f"/polls/{p1['id']}/responses", json={"numeric_answer": 3.145}).status_code == 200
    assert ann.post(f"/polls/{p2['id']}/responses", json={"text_answer": " Stack "}).status_code == 200
    assert ann.post(f"/polls/{p2['id']}/responses", json={}).status_code == 400
    assert prof.get(f"/polls/{p2['id']}/results").json()["answers"] == [{"answer": "stack", "count": 1}]
    open_polls = ann.get(f"/courses/{cid}/polls", params={"status": "open"}).json()
    assert len(open_polls) == 2 and all(p["my_response"] for p in open_polls)


# --- permissions -------------------------------------------------------------------

def test_permissions(app, lecture):
    prof, ta, ann, cid, q = lecture["prof"], lecture["ta"], lecture["ann"], lecture["cid"], lecture["q"]
    outsider = login(app, "out99999@uconn.edu")
    assert outsider.get(f"/courses/{cid}").status_code == 404          # course hidden
    assert ann.post(f"/courses/{cid}/polls", json={"question_id": q["id"]}).status_code == 403
    assert ann.get(f"/courses/{cid}/roster").status_code == 403
    assert ann.get(f"/questions/{q['id']}").status_code == 404        # answer key not reachable
    assert ann.get(f"/courses/{cid}/export/participation.csv").status_code == 403
    assert ann.get(f"/courses/{cid}/participation/sessions").status_code == 403
    poll = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"]}).json()
    r = outsider.post(f"/polls/{poll['id']}/responses", json={"option_ids": [q["options"][0]["id"]]})
    assert r.status_code == 404  # not without the code (see test_anyone_with_the_code_can_answer)
    # TA can run polls but can't add instructors or delete the course
    assert ta.post(f"/polls/{poll['id']}/close").status_code == 200
    assert ta.post(f"/courses/{cid}/instructors", json={"identifier": "abc12345"}).status_code == 403
    assert ta.delete(f"/courses/{cid}").status_code == 403


def test_end_of_semester(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    assert prof.post(f"/courses/{cid}/archive").json()["archived_at"]
    assert prof.get("/courses").json() == []
    assert len(prof.get("/courses", params={"include_archived": True}).json()) == 1
    r = prof.post(f"/courses/{cid}/polls", json={"question_id": lecture["q"]["id"]})
    assert r.status_code == 400 and "archived" in r.json()["detail"]
    prof.post(f"/courses/{cid}/unarchive")
    summary = prof.delete(f"/courses/{cid}").json()
    assert summary["students"] == 2
    assert prof.get(f"/courses/{cid}").status_code == 404


# --- roster, banks, media ------------------------------------------------------------

def test_roster_endpoints(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    with open(ROOT / "samples" / "studentadmin-template.xlsx", "rb") as f:
        r = prof.post(f"/courses/{cid}/roster/import", files={"file": ("roster.xlsx", f)})
    assert r.status_code == 200 and r.json()["enrolled"] == 1
    assert prof.post(f"/courses/{cid}/roster/import", files={"file": ("x.xlsx", b"not a spreadsheet")}).status_code == 400
    r = prof.post(f"/courses/{cid}/roster", json={"identifier": "prof01"})
    assert r.status_code == 400 and "not a valid NetID" in r.json()["detail"]
    assert prof.post(f"/courses/{cid}/roster", json={"identifier": "new12345"}).json()["enrolled"] == 1
    roster = prof.get(f"/courses/{cid}/roster").json()
    assert len(roster) == 4
    ann_id = next(e["user"]["id"] for e in roster if e["user"]["net_id"] == "aab11111")
    assert prof.delete(f"/courses/{cid}/roster/{ann_id}").status_code == 204
    assert len(prof.get(f"/courses/{cid}/roster").json()) == 3
    assert lecture["ann"].get(f"/courses/{cid}").status_code == 404


def test_roster_csv_reimport_and_drop_missing(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    # New StudentAdmin export: Bob is still in, Ann dropped the course, Cat joined.
    csv = b"NetID,Email\r\nbba22222,BOB.BAKER@uconn.edu\r\nCCA33333,Cat.Cole@UConn.edu\r\n"
    r = prof.post(f"/courses/{cid}/roster/import", files={"file": ("roster.csv", csv, "text/csv")})
    assert r.status_code == 200
    res = r.json()
    assert (res["enrolled"], res["unchanged"], res["dropped"]) == (1, 1, 0)
    assert [u["net_id"] for u in res["added"]] == ["cca33333"]
    assert [u["net_id"] for u in res["missing"]] == ["aab11111"]
    assert len(prof.get(f"/courses/{cid}/roster").json()) == 3  # nobody dropped yet

    r = prof.post(f"/courses/{cid}/roster/drop", json={"user_ids": [u["id"] for u in res["missing"]]})
    assert r.json() == {"dropped": 1}
    assert {e["user"]["net_id"] for e in prof.get(f"/courses/{cid}/roster").json()} == {"bba22222", "cca33333"}
    assert lecture["ann"].post(f"/courses/{cid}/roster/drop", json={"user_ids": []}).status_code in (403, 404)

    bad = prof.post(f"/courses/{cid}/roster/import", files={"file": ("x.csv", b"foo,bar\n1,2\n")})
    assert bad.status_code == 400 and "header row" in bad.json()["detail"]


def test_banks_and_media(app, lecture):
    prof, ta, cid = lecture["prof"], lecture["ta"], lecture["cid"]
    up = prof.post("/media", files={"file": ("pasted.png", tiny_png(), "image/png")})
    assert up.status_code == 201
    media = up.json()
    assert prof.post("/media", files={"file": ("same.png", tiny_png())}).json()["id"] == media["id"]  # de-duplicated
    assert prof.post("/media", files={"file": ("evil.png", b"<script>", "image/png")}).status_code == 400
    path = media["url"].replace("http://api.test", "")
    assert prof.get(path).content == tiny_png()
    assert TestClient(app).get(path).status_code == 401

    bank = prof.post("/banks", json={"name": "Week 1", "course_id": cid}).json()
    q = prof.post("/questions", json={"type": "mc_single", "body_md": "", "body_media_id": media["id"],
                                      "bank_id": bank["id"],
                                      "options": [{"text_md": "x", "is_correct": True}, {"text_md": "y"}]}).json()
    assert q["body_media_url"] == media["url"]
    assert [b["question_count"] for b in ta.get("/banks").json()] == [1]  # TA sees the course's bank
    detail = prof.get(f"/banks/{bank['id']}").json()
    assert detail["questions"][0]["id"] == q["id"]
    copy = prof.post(f"/banks/{bank['id']}/copy", json={"name": "Week 1 (Fall)"}).json()
    assert copy["question_count"] == 1
    assert prof.delete(f"/questions/{q['id']}").status_code == 204


# --- live updates -----------------------------------------------------------------

def test_websocket_live_updates(lecture):
    prof, ann, cid, q = lecture["prof"], lecture["ann"], lecture["cid"], lecture["q"]
    with prof.websocket_connect(f"/ws/courses/{cid}") as prof_ws, ann.websocket_connect(f"/ws/courses/{cid}") as ann_ws:
        assert prof_ws.receive_json()["role"] == "owner"
        assert ann_ws.receive_json()["role"] == "student"

        poll = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"]}).json()
        for ws in (prof_ws, ann_ws):
            msg = ws.receive_json()
            assert msg["type"] == "poll_opened" and msg["poll"]["id"] == poll["id"]
            assert msg["poll"]["question"]["answer_revealed"] is False  # broadcast is student-safe

        ann.post(f"/polls/{poll['id']}/responses", json={"option_ids": [q["options"][1]["id"]]})
        msg = prof_ws.receive_json()
        assert msg["type"] == "results" and msg["results"]["responses"] == 1

        # Showing results sends the answer key to students; hiding it tells them to stop.
        prof.patch(f"/polls/{poll['id']}", json={"show_results": True})
        for ws in (prof_ws, ann_ws):
            msg = ws.receive_json()
            assert msg["type"] == "results"
            assert any(o["is_correct"] for o in msg["results"]["options"])
        prof.patch(f"/polls/{poll['id']}", json={"show_results": False})
        for ws in (prof_ws, ann_ws):
            assert ws.receive_json() == {"type": "results_hidden", "poll_id": poll["id"]}
        assert prof_ws.receive_json()["type"] == "results"  # instructors still get live counts

        prof.post(f"/polls/{poll['id']}/close")
        assert prof_ws.receive_json() == {"type": "poll_closed", "poll_id": poll["id"], "reason": "manual"}
        # The student got no results message (results hidden), so the next one is the close:
        assert ann_ws.receive_json() == {"type": "poll_closed", "poll_id": poll["id"], "reason": "manual"}


def test_websocket_requires_login_and_membership(app, lecture):
    from starlette.websockets import WebSocketDisconnect
    with (pytest.raises(WebSocketDisconnect) as exc, 
          TestClient(app).websocket_connect(f"/ws/courses/{lecture['cid']}") as ws):
            ws.receive_json()
    assert exc.value.code == 4401
    outsider = login(app, "out99999@uconn.edu")
    with (pytest.raises(WebSocketDisconnect) as exc, 
          outsider.websocket_connect(f"/ws/courses/{lecture['cid']}") as ws):
            ws.receive_json()
    assert exc.value.code == 4403


# --- running under a path prefix (e.g. huskypoll.cse.uconn.edu/cse1010) -----------

HOST = "https://huskypoll.cse.uconn.edu"
# The test client talks plain http to the same host (its cookie handling skips wss://).
CLIENT_BASE = "http://huskypoll.cse.uconn.edu"


def prefixed_app(tmp_path, prefix):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        name = prefix.strip("/").replace("/", "_")
        settings = Settings(db_path=tmp_path / f"{name}.db", media_dir=tmp_path / f"media_{name}",
                            secret_key="test-secret", dev_login=True, public_url=f"{HOST}{prefix}")
    return create_app(settings)


@pytest.mark.parametrize("prefix", ["/cse1010", "/test-version1", "/courses/fall-2027/cse2050"])
def test_app_works_under_a_path_prefix(tmp_path, prefix):
    app = prefixed_app(tmp_path, prefix)
    c = TestClient(app, base_url=CLIENT_BASE, follow_redirects=False)
    # Works whether the reverse proxy keeps the prefix or strips it
    assert c.get(f"{prefix}/health").status_code == 200
    assert c.get("/health").status_code == 200
    assert f"{prefix}/openapi.json" in c.get(f"{prefix}/docs").text

    r = c.post(f"{prefix}/auth/dev-login", json={"email": "pat.prof@uconn.edu", "net_id": "prf00001", "role": "instructor"})
    assert f"path={prefix}" in r.headers["set-cookie"]
    assert c.get(f"{prefix}/me").status_code == 200

    # Every URL the API hands out includes the prefix
    login_redirect = c.get(f"{prefix}/auth/login").headers["location"]
    assert f"service=https%3A%2F%2Fhuskypoll.cse.uconn.edu{prefix.replace('/', '%2F')}%2Fauth%2Fcas%2Fcallback" in login_redirect
    img = c.post(f"{prefix}/media", files={"file": ("a.png", tiny_png())}).json()
    assert img["url"].startswith(f"{HOST}{prefix}/media/")
    assert c.get(img["url"].replace(HOST, "")).content == tiny_png()
    cid = c.post(f"{prefix}/courses", json={"term": "T", "subject": "CSE", "catalog": "1010", "title": "Intro"}).json()["id"]
    q = c.post(f"{prefix}/questions", json={"type": "mc_single", "body_md": "?", "body_media_id": img["id"],
                                            "options": [{"text_md": "a", "is_correct": True}, {"text_md": "b"}]}).json()
    assert q["body_media_url"] == img["url"]
    # The test client sends WebSocket requests to its default host, so pass the login cookie explicitly
    cookie = {"cookie": f"huskypoll_session={c.cookies.get('huskypoll_session')}"}
    with c.websocket_connect(f"{prefix}/ws/courses/{cid}", headers=cookie) as ws:
        assert ws.receive_json()["type"] == "hello"
        poll = c.post(f"{prefix}/courses/{cid}/polls", json={"question_id": q["id"]}).json()
        assert ws.receive_json()["type"] == "poll_opened"
    assert poll["join_url"] == f"{HOST}{prefix}/join/{poll['access_code']}"
    assert c.get(f"{prefix}/polls/{poll['id']}/qr.svg").status_code == 200

    # CAS sends the user back to the frontend under the same prefix
    c.get(f"{prefix}/auth/login", params={"next": "/courses/1"})
    app.state.cas_validator = lambda s, t: {"net_id": "jos10001", "email": "jonathan.smith@uconn.edu"}
    assert c.get(f"{prefix}/auth/cas/callback", params={"ticket": "x"}).headers["location"] == f"{HOST}{prefix}/courses/1"


def test_two_copies_on_one_domain_keep_separate_logins(tmp_path):
    a = TestClient(prefixed_app(tmp_path, "/cse1010"), base_url=CLIENT_BASE)
    b_app = prefixed_app(tmp_path, "/test-version1")
    a.post("/cse1010/auth/dev-login", json={"email": "pat.prof@uconn.edu", "net_id": "prf00001", "role": "instructor"})
    assert a.get("/cse1010/me").status_code == 200
    # Same browser (same cookie jar) visiting the other copy is not logged in there
    b = TestClient(b_app, base_url=CLIENT_BASE, cookies=a.cookies)
    assert b.get("/test-version1/me").status_code == 401


def test_frontend_can_live_elsewhere(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        app = create_app(Settings(db_path=tmp_path / "x.db", media_dir=tmp_path / "m", secret_key="k", dev_login=True,
                                  public_url=f"{HOST}/cse1010/api", frontend_url=f"{HOST}/cse1010/"))
    c = TestClient(app, base_url=CLIENT_BASE)
    c.post("/cse1010/api/auth/dev-login", json={"email": "pat.prof@uconn.edu", "net_id": "prf00001", "role": "instructor"})
    cid = c.post("/cse1010/api/courses", json={"term": "T", "subject": "C", "catalog": "1", "title": "t"}).json()["id"]
    q = c.post("/cse1010/api/questions", json={"type": "free_text", "body_md": "?"}).json()
    poll = c.post(f"/cse1010/api/courses/{cid}/polls", json={"question_id": q["id"]}).json()
    assert poll["join_url"] == f"{HOST}/cse1010/join/{poll['access_code']}"


@pytest.mark.parametrize("bad", ["huskypoll.cse.uconn.edu", "ftp://x.edu", "https://x.edu/a?b=1", "https://"])
def test_bad_public_url_rejected(tmp_path, bad):
    with pytest.raises(ValueError, match="public_url"):
        Settings(db_path=tmp_path / "x.db", secret_key="k", public_url=bad)


# --- account roles ----------------------------------------------------------------

def test_role_rules_in_the_api(app, lecture):
    ta, ann = lecture["ta"], lecture["ann"]
    guest = login(app, "gus12345@uconn.edu")
    assert guest.get("/me").json()["role"] == "guest"
    assert ann.get("/me").json()["role"] == "student"      # roster import made her a student
    assert ta.get("/me").json()["role"] == "ta"            # being added as TA made them a TA

    course = {"term": "T", "subject": "X", "catalog": "1", "title": "t"}
    r = guest.post("/courses", json=course)
    assert r.status_code == 403 and "only instructors and admins" in r.json()["detail"]
    assert ann.post("/courses", json=course).status_code == 403
    assert ta.post("/courses", json=course).status_code == 403

    # Students and guests can't write questions or upload images; TAs can
    q = {"type": "free_text", "body_md": "?"}
    assert ann.post("/questions", json=q).status_code == 403
    assert guest.post("/media", files={"file": ("a.png", tiny_png())}).status_code == 403
    assert ta.post("/questions", json=q).status_code == 201
    assert ann.post("/banks", json={"name": "mine"}).status_code == 403


def test_admin_manages_roles(app):
    admin = login(app, "adm00001@uconn.edu", role="admin")
    pat = login(app, "pat.prof@uconn.edu", "prf00001")
    assert pat.post("/courses", json={"term": "T", "subject": "X", "catalog": "1", "title": "t"}).status_code == 403
    pat_id = pat.get("/me").json()["id"]

    assert pat.get("/users").status_code == 403
    assert pat.patch(f"/users/{pat_id}/role", json={"role": "admin"}).status_code == 403
    found = admin.get("/users", params={"q": "prf"}).json()
    assert [u["net_id"] for u in found] == ["prf00001"]
    assert admin.patch(f"/users/{pat_id}/role", json={"role": "instructor"}).json()["role"] == "instructor"
    assert pat.post("/courses", json={"term": "T", "subject": "X", "catalog": "1", "title": "t"}).status_code == 201
    assert [u["net_id"] for u in admin.get("/users", params={"role": "instructor"}).json()] == ["prf00001"]
    assert admin.patch(f"/users/{pat_id}/role", json={"role": "boss"}).status_code == 422

    admin_id = admin.get("/me").json()["id"]
    r = admin.patch(f"/users/{admin_id}/role", json={"role": "guest"})
    assert r.status_code == 400 and "at least one admin" in r.json()["detail"]


def test_admin_and_instructor_netids_from_settings(tmp_path):
    app = create_app(make_settings(tmp_path, admin_net_ids=["adm00001"], instructor_net_ids=["prf00001"]))
    assert login(app, "adm00001@uconn.edu").get("/me").json()["role"] == "admin"
    assert login(app, "pat.prof@uconn.edu", "prf00001").get("/me").json()["role"] == "instructor"
    assert login(app, "ann.able@uconn.edu", "aab11111").get("/me").json()["role"] == "guest"


# --- the whole site: frontend at SITE_URL/, API at SITE_URL/api ----------------------

def site_app(tmp_path, site, dist=None, **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return create_app(Settings(db_path=tmp_path / "site.db", media_dir=tmp_path / "media", secret_key="k",
                                   dev_login=True, site_url=site, frontend_dist=dist, **kw))


def fake_dist(tmp_path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><html><head><meta charset="UTF-8" />'
                                     '<script type="module" src="./assets/app.js"></script></head>'
                                     '<body><div id="root"></div></body></html>')
    (dist / "assets" / "app.js").write_text("console.log('hi')")
    (dist / "favicon.svg").write_text("<svg/>")
    return dist


def test_default_api_lives_under_api(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        app = create_app(Settings(db_path=tmp_path / "d.db", media_dir=tmp_path / "m", secret_key="k"))
    c = TestClient(app)
    assert c.get("/api/health").json() == {"ok": True}
    assert "/api/openapi.json" in c.get("/api/docs").text


@pytest.mark.parametrize("path", ["/cse1010/api/health", "/api/health", "/health"])
def test_site_api_any_proxy_style(tmp_path, path):
    c = TestClient(site_app(tmp_path, f"{HOST}/cse1010"), base_url=CLIENT_BASE)
    assert c.get(path).json() == {"ok": True}


def test_site_urls_point_at_the_right_places(tmp_path):
    app = site_app(tmp_path, f"{HOST}/cse1010")
    c = TestClient(app, base_url=CLIENT_BASE, follow_redirects=False)
    r = c.post("/cse1010/api/auth/dev-login", json={"email": "pat.prof@uconn.edu", "net_id": "prf00001",
                                                     "role": "instructor"})
    assert "path=/cse1010/api" in r.headers["set-cookie"]
    assert "cse1010%2Fapi%2Fauth%2Fcas%2Fcallback" in c.get("/cse1010/api/auth/login").headers["location"]
    img = c.post("/cse1010/api/media", files={"file": ("a.png", tiny_png())}).json()
    assert img["url"].startswith(f"{HOST}/cse1010/api/media/")
    cid = c.post("/cse1010/api/courses", json={"term": "T", "subject": "C", "catalog": "1", "title": "t"}).json()["id"]
    q = c.post("/cse1010/api/questions", json={"type": "free_text", "body_md": "?"}).json()
    poll = c.post(f"/cse1010/api/courses/{cid}/polls", json={"question_id": q["id"]}).json()
    assert poll["join_url"] == f"{HOST}/cse1010/join/{poll['access_code']}"   # a frontend page
    c.get("/cse1010/api/auth/login", params={"next": "/courses/1"})
    app.state.cas_validator = lambda s, t: {"net_id": "jos10001", "email": "jonathan.smith@uconn.edu"}
    assert c.get("/cse1010/api/auth/cas/callback", params={"ticket": "x"}).headers["location"] == f"{HOST}/cse1010/courses/1"


@pytest.mark.parametrize("prefix_kept", [True, False])
def test_site_serves_the_frontend(tmp_path, prefix_kept):
    app = site_app(tmp_path, f"{HOST}/cse1010", dist=fake_dist(tmp_path))
    c = TestClient(app, base_url=CLIENT_BASE, follow_redirects=False)
    p = "/cse1010" if prefix_kept else ""   # with or without the proxy stripping the prefix

    for page in ("/", "/courses/3", "/join/ABCDE"):   # React routes all get index.html
        r = c.get(p + page)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
        assert '<base href="/cse1010/">' in r.text
        assert '"apiBase": "/cse1010/api"' in r.text and '"basePath": "/cse1010"' in r.text
    asset = c.get(p + "/assets/app.js")
    assert asset.text == "console.log('hi')" and "immutable" in asset.headers["cache-control"]
    assert c.get(p + "/favicon.svg").text == "<svg/>"
    assert c.get(p + "/assets/missing.js").status_code == 404
    assert c.get(p + "/api/health").json() == {"ok": True}
    assert c.post(p + "/courses", json={}).status_code == 405
    if prefix_kept:
        r = c.get("/cse1010?x=1")
        assert r.status_code == 308 and r.headers["location"] == "/cse1010/?x=1"

    # Login and live updates through the same site. (When the proxy strips the prefix the
    # browser still sends the /cse1010/api cookie; the test client can't know that, so pass it.)
    c.post(p + "/api/auth/dev-login", json={"email": "pat.prof@uconn.edu", "net_id": "prf00001", "role": "instructor"})
    cookie = {"cookie": f"huskypoll_session={c.cookies.get('huskypoll_session')}"}
    cid = c.post(p + "/api/courses", headers=cookie,
                 json={"term": "T", "subject": "C", "catalog": "1", "title": "t"}).json()["id"]
    with c.websocket_connect(f"{p}/api/ws/courses/{cid}", headers=cookie) as ws:
        assert ws.receive_json()["type"] == "hello"


def test_site_at_domain_root(tmp_path):
    c = TestClient(site_app(tmp_path, HOST, dist=fake_dist(tmp_path)), base_url=CLIENT_BASE)
    r = c.get("/courses/3")
    assert '<base href="/">' in r.text and '"apiBase": "/api"' in r.text
    assert c.get("/api/health").json() == {"ok": True}


def test_frontend_files_cannot_escape_dist(tmp_path):
    (tmp_path / "secret.txt").write_text("top secret")
    c = TestClient(site_app(tmp_path, f"{HOST}/cse1010", dist=fake_dist(tmp_path)), base_url=CLIENT_BASE)
    for path in ("/cse1010/../secret.txt", "/cse1010/%2e%2e/secret.txt", "/cse1010/assets/../../secret.txt"):
        assert "top secret" not in c.get(path).text


def test_frontend_dist_without_build_is_a_clear_error(tmp_path):
    with pytest.raises(RuntimeError, match="npm run build"):
        site_app(tmp_path, HOST, dist=tmp_path / "nothing-here")


# --- poll sets: several questions asked one at a time ------------------------

def test_poll_set_asks_questions_one_at_a_time(lecture):
    prof, ann, cid, q1 = lecture["prof"], lecture["ann"], lecture["cid"], lecture["q"]
    q2 = prof.post("/questions", json={"type": "numeric", "body_md": "3*3?", "numeric_answer": 9}).json()
    q3 = prof.post("/questions", json={"type": "free_text", "body_md": "Name a sort."}).json()

    r = prof.post(f"/courses/{cid}/polls/set", json={"question_ids": [q2["id"], q1["id"], q3["id"]]})
    assert r.status_code == 201, r.text
    first, second, third = r.json()
    assert [p["status"] for p in (first, second, third)] == ["open", "draft", "draft"]
    assert [p["duration_seconds"] for p in (first, second, third)] == [60, 60, 60]  # one-minute default
    assert first["question"]["id"] == q2["id"]  # the order the instructor chose
    assert first["position"] < second["position"] < third["position"]
    code = first["access_code"]

    # students see only what has been asked
    listed = ann.get(f"/courses/{cid}/polls").json()
    assert [p["id"] for p in listed] == [first["id"]]
    assert ann.get(f"/polls/{second['id']}").status_code == 404
    assert ann.post(f"/polls/{second['id']}/responses", json={"option_ids": []}).status_code >= 400

    assert ann.post(f"/polls/{first['id']}/responses", json={"numeric_answer": 9}).status_code == 200
    assert prof.post(f"/polls/{first['id']}/close").status_code == 200

    # between questions the code still finds the set
    between = ann.get(f"/polls/by-code/{code}").json()
    assert between["id"] == first["id"] and between["status"] == "closed"

    # the next question keeps the same code
    nxt = prof.post(f"/polls/{second['id']}/open").json()
    assert nxt["status"] == "open" and nxt["access_code"] == code
    assert ann.get(f"/polls/by-code/{code}").json()["id"] == second["id"]
    assert prof.post(f"/polls/{second['id']}/open").status_code == 400  # already open

    # a queued question can be dropped before it is asked, but not after
    assert prof.delete(f"/polls/{second['id']}").status_code == 400
    assert ann.delete(f"/polls/{third['id']}").status_code == 403
    assert prof.delete(f"/polls/{third['id']}").status_code == 204
    assert prof.post(f"/polls/{second['id']}/close").status_code == 200
    assert ann.get(f"/polls/by-code/{code}").status_code == 404  # nothing left in the set


def test_poll_set_needs_an_instructor_and_questions(lecture):
    ann, prof, cid, q = lecture["ann"], lecture["prof"], lecture["cid"], lecture["q"]
    assert ann.post(f"/courses/{cid}/polls/set", json={"question_ids": [q["id"]]}).status_code == 403
    assert prof.post(f"/courses/{cid}/polls/set", json={"question_ids": []}).status_code == 422
    r = prof.post(f"/courses/{cid}/polls/set", json={"question_ids": [q["id"]], "open_first": False})
    assert r.json()[0]["status"] == "draft"


# --- joining with the code without being on the roster ----------------------------

def test_anyone_with_the_code_can_answer(app, lecture):
    prof, cid, q = lecture["prof"], lecture["cid"], lecture["q"]
    visitor = login(app, "vis12345@uconn.edu")
    poll = prof.post(f"/courses/{cid}/polls", json={"question_id": q["id"]}).json()
    right = next(o["id"] for o in q["options"] if o["is_correct"])

    # without the code: nothing
    assert visitor.get(f"/polls/{poll['id']}").status_code == 404
    assert visitor.get(f"/courses/{cid}/polls", params={"session_id": poll["session_id"]}).status_code == 404

    # with the code: this lecture's poll, and nothing else in the course
    found = visitor.get(f"/polls/by-code/{poll['access_code']}")
    assert found.status_code == 200 and found.json()["question"]["options"][0].get("is_correct") is None
    assert visitor.post(f"/polls/{poll['id']}/responses", json={"option_ids": [right]}).status_code == 200
    assert len(visitor.get(f"/courses/{cid}/polls", params={"session_id": poll["session_id"]}).json()) == 1
    assert visitor.get(f"/courses/{cid}/polls").status_code == 404
    assert visitor.get(f"/courses/{cid}").status_code == 404
    assert visitor.get(f"/courses/{cid}/history").status_code == 404
    assert visitor.get("/courses").json() == []
    with visitor.websocket_connect(f"/ws/courses/{cid}") as ws:
        assert ws.receive_json()["role"] == "guest"

    # results and the answer key once closed
    assert visitor.get(f"/polls/{poll['id']}/results").status_code == 403  # not shared yet
    prof.patch(f"/polls/{poll['id']}", json={"show_results": True})
    assert visitor.get(f"/polls/{poll['id']}/results").json()["responses"] == 1
    prof.post(f"/polls/{poll['id']}/close")
    closed = visitor.get(f"/polls/{poll['id']}").json()
    assert closed["my_response"]["is_correct"] is True

    # the instructor sees who wasn't on the roster; grades cover the roster only
    rows = prof.get(f"/polls/{poll['id']}/responses").json()
    assert [r["on_roster"] for r in rows] == [False]
    totals = prof.get(f"/courses/{cid}/participation").json()
    assert "vis12345" not in [t["net_id"] for t in totals] and len(totals) == 2
    ann_row = next(t for t in totals if t["net_id"] == "aab11111")
    assert ann_row["answered"] == 0


# --- Lecture Q&A ---------------------------------------------------------------
def test_lecture_qa_without_poll(lecture):
    prof, ann, bob, cid = (lecture[k] for k in ("prof", "ann", "bob", "cid"))
    sid = prof.post(f"/courses/{cid}/sessions", json={"title": "Lecture Q&A"}).json()["id"]
    path = f"/sessions/{sid}/qa"
    assert ann.get(path).json() == []
    result = ann.post(path, json={"body": "  Can someone explain recursion?  "})
    assert result.status_code == 201, result.text
    question = result.json()
    assert question["body"] == "Can someone explain recursion?"
    assert question["author_name"] == "Ann Able"
    assert question["reply_count"] == 0
    assert question["created_at"].endswith("Z")
    replies = f"{path}/{question['id']}/replies"
    assert bob.post(replies, json={"body": "A function calling itself."}).status_code == 201
    assert prof.post(replies, json={"body": "Remember the base case!"}).status_code == 201
    assert [r["body"] for r in ann.get(replies).json()] == ["A function calling itself.", "Remember the base case!"]
    assert prof.get(path).json()[0]["reply_count"] == 2
    assert "email" not in str(ann.get(path).json())


def test_lecture_qa_permissions_and_validation(lecture, app):
    prof, ann, cid = (lecture[k] for k in ("prof", "ann", "cid"))
    outsider = login(app, "out.side@uconn.edu", "out12345")
    sid = prof.post(f"/courses/{cid}/sessions", json={"title": "Lecture Q&A"}).json()["id"]
    path = f"/sessions/{sid}/qa"
    qid = ann.post(path, json={"body": "Question"}).json()["id"]
    replies = f"{path}/{qid}/replies"
    assert TestClient(app).get(path).status_code == 401
    for url in (path, replies):
        assert outsider.get(url).status_code == 404
        assert outsider.post(url, json={"body": "No access"}).status_code == 404
        assert ann.post(url, json={"body": " \n \t"}).status_code == 400
        assert ann.post(url, json={"body": "a" * 2001}).status_code == 422
    other = prof.post("/courses", json={"term": "Spring 2027", "subject": "CSE", "catalog": "9999", "title": "Other"}).json()["id"]
    other_sid = prof.post(f"/courses/{other}/sessions", json={"title": "Other lecture"}).json()["id"]
    assert prof.get(f"/sessions/{other_sid}/qa/{qid}/replies").status_code == 404
    assert prof.post(f"/sessions/{other_sid}/qa/{qid}/replies", json={"body": "Wrong course"}).status_code == 404
    assert prof.post(f"/courses/{cid}/archive").status_code == 200
    for url in (path, replies):
        assert ann.get(url).status_code == 200
        assert ann.post(url, json={"body": "Archived"}).status_code == 400


def test_lecture_qa_pagination_and_live_updates(lecture):
    prof, ann, cid = (lecture[k] for k in ("prof", "ann", "cid"))
    sid = prof.post(f"/courses/{cid}/sessions", json={"title": "Lecture Q&A"}).json()["id"]
    path = f"/sessions/{sid}/qa"
    with prof.websocket_connect(f"/ws/courses/{cid}") as ws:
        assert ws.receive_json()["type"] == "hello"
        qid = ann.post(path, json={"body": "Live question"}).json()["id"]
        assert ws.receive_json() == {"type": "qa_changed", "session_id": sid}
        prof.post(f"{path}/{qid}/replies", json={"body": "Live reply"})
        assert ws.receive_json() == {"type": "qa_changed", "session_id": sid}
    for i in range(30):
        assert ann.post(path, json={"body": f"Question {i}"}).status_code == 201
    page = prof.get(path).json()
    assert len(page) == 30
    older = prof.get(path, params={"before_id": page[-1]["id"]}).json()
    assert [q["id"] for q in older] == [qid]
    assert not {q["id"] for q in page} & {q["id"] for q in older}


def test_lecture_qa_isolation_and_lecture_access(lecture):
    prof, ann, cid = (lecture[k] for k in ("prof", "ann", "cid"))
    first = prof.post(f"/courses/{cid}/sessions", json={"title": "First lecture"}).json()["id"]
    second = prof.post(f"/courses/{cid}/sessions", json={"title": "Second lecture"}).json()["id"]
    qid = ann.post(f"/sessions/{first}/qa", json={"body": "First only"}).json()["id"]
    assert prof.post(f"/sessions/{second}/qa", json={"body": "Instructor question"}).status_code == 201
    assert [q["body"] for q in ann.get(f"/sessions/{second}/qa").json()] == ["Instructor question"]
    assert ann.get(f"/sessions/{second}/qa/{qid}/replies").status_code == 404
    assert ann.post(f"/sessions/{second}/qa/{qid}/replies", json={"body": "Wrong lecture"}).status_code == 404
    assert ann.get(f"/sessions/{first}").json()["qa_count"] == 1
    assert ann.get(f"/courses/{cid}/sessions").status_code == 200
    assert ann.delete(f"/sessions/{first}").status_code == 403
    assert prof.delete(f"/sessions/{first}").status_code == 400
    assert len(ann.get(f"/sessions/{first}/qa").json()) == 1
    # The former global API is gone; old clients cannot create unscoped posts.
    assert ann.post(f"/courses/{cid}/qa", json={"body": "Unscoped"}).status_code == 404


def test_roster_preview_is_read_only_and_confirm_revalidates(app, lecture):
    from sqlalchemy import func, select

    from app.database.models import EventLog, User

    prof, cid = lecture["prof"], lecture["cid"]
    path = f"/courses/{cid}/roster/import"
    with app.state.session_factory() as db:
        before = (db.scalar(select(func.count()).select_from(User)),
                  db.scalar(select(func.count()).select_from(EventLog)))
    original = prof.get(f"/courses/{cid}/roster").json()
    data = b"NetID,Email,Name\naab11111,ann.able@uconn.edu,Ann Able\nnew12345,new12345@uconn.edu,New Student\nNEW12345,new12345@uconn.edu,New Student\nbad,,Invalid Student\n"
    upload = {"file": ("roster.csv", data, "text/csv")}
    response = prof.post(path + "?preview=true", files=upload)
    assert response.status_code == 200
    report = response.json()
    assert report["counts"] == {"added": 1, "unchanged": 1, "reactivated": 0, "invalid": 1, "duplicate": 1}
    assert [row["row"] for row in report["rows"]] == [1, 2, 3, 4]
    assert len(report["missing"]) == 1
    assert prof.get(f"/courses/{cid}/roster").json() == original
    with app.state.session_factory() as db:
        assert before == (db.scalar(select(func.count()).select_from(User)),
                          db.scalar(select(func.count()).select_from(EventLog)))
    confirmed = prof.post(path, files=upload)
    assert confirmed.status_code == 200
    assert confirmed.json()["enrolled"] == 1
    assert [row["row"] for row in confirmed.json()["skipped"]] == [3, 4]
    assert len(prof.get(f"/courses/{cid}/roster").json()) == 3
    assert lecture["ann"].post(path + "?preview=true", files=upload).status_code == 403


def test_roster_preview_restore_and_conflict(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    path = f"/courses/{cid}/roster/import?preview=true"
    roster = prof.get(f"/courses/{cid}/roster").json()
    ann_id = next(e["user"]["id"] for e in roster if e["user"]["net_id"] == "aab11111")
    prof.delete(f"/courses/{cid}/roster/{ann_id}")
    data = b"NetID,Email\naab11111,ann.able@uconn.edu\nbba22222,ann.able@uconn.edu\n"
    response = prof.post(path, files={"file": ("r.csv", data)})
    assert response.json()["counts"]["reactivated"] == 1
    assert response.json()["counts"]["invalid"] == 1
    assert len(prof.get(f"/courses/{cid}/roster").json()) == 1


def test_roster_preview_xlsx_empty_and_size(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    path = f"/courses/{cid}/roster/import?preview=true"
    with open(ROOT / "samples" / "studentadmin-template.xlsx", "rb") as file:
        result = prof.post(path, files={"file": ("roster.xlsx", file)})
    assert result.status_code == 200
    assert result.json()["counts"]["added"] == 1
    empty = prof.post(path, files={"file": ("empty.csv", b"NetID,Email\n")})
    assert empty.json()["rows"] == []
    assert prof.post(path, files={"file": ("large.csv", b"x" * (5 * 1024 * 1024 + 1))}).status_code == 413


def test_roster_import_existing_only_retains_missing_review(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    path = f"/courses/{cid}/roster/import"
    upload = {"file": ("roster.csv", b"NetID,Email\naab11111,ann.able@uconn.edu\n")}
    report = prof.post(path + "?preview=true", files=upload).json()
    assert report["counts"]["added"] == report["counts"]["reactivated"] == 0
    assert len(report["missing"]) == 1
    result = prof.post(path, files=upload).json()
    assert result["enrolled"] == result["reactivated"] == result["dropped"] == 0
    assert len(result["missing"]) == 1
    assert len(prof.get(f"/courses/{cid}/roster").json()) == 2
    assert prof.post(f"/courses/{cid}/roster/drop",
                     json={"user_ids": [u["id"] for u in result["missing"]]}).json()["dropped"] == 1


def test_roster_import_skips_conflicting_identifiers(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    result = prof.post(f"/courses/{cid}/roster/import", files={"file": ("r.csv",
        b"NetID,Email\nbba22222,ann.able@uconn.edu\nnew12345,new12345@uconn.edu\n")})
    assert result.status_code == 200
    assert result.json()["enrolled"] == 1
    assert result.json()["skipped"][0]["row"] == 1


@pytest.mark.parametrize("spreadsheet", [False, True])
def test_roster_separate_name_columns_preview_and_import(lecture, spreadsheet):
    import io

    from openpyxl import Workbook

    rows = [["ID", "First Name", "Last Name"], ["9876543", "Mary Ann", "de la Cruz"]]
    if spreadsheet:
        book = Workbook()
        for row in rows:
            book.active.append(row)
        stream = io.BytesIO()
        book.save(stream)
        book.close()
        upload = {"file": ("roster.xlsx", stream.getvalue())}
    else:
        upload = {"file": ("roster.csv", b"ID,First Name,Last Name\n9876543,Mary Ann,de la Cruz\n")}
    prof, cid = lecture["prof"], lecture["cid"]
    path = f"/courses/{cid}/roster/import"
    report = prof.post(path + "?preview=true", files=upload)
    assert report.status_code == 200
    assert report.json()["rows"][0]["name"] == "Mary Ann de la Cruz"
    assert report.json()["counts"]["added"] == 1
    assert len(prof.get(f"/courses/{cid}/roster").json()) == 2
    assert prof.post(path, files=upload).json()["enrolled"] == 1
    user = next(e["user"] for e in prof.get(f"/courses/{cid}/roster").json()
                if e["user"]["student_id"] == "9876543")
    assert user["first_name"] == "Mary Ann"
    assert user["last_name"] == "de la Cruz"


@pytest.mark.parametrize("columns,values,expected", [
    ("Name", '\"Smith, Jordan\"', ("Jordan", "Smith")),
    ("First Name,Last Name", "Jordan,Smith", ("Jordan", "Smith")),
    ("first_name,last_name", "Jordan,Smith", ("Jordan", "Smith")),
    ("FirstName,LastName,Name", 'Jordan,Smith,\"Wrong, Person\"', ("Jordan", "Smith")),
    ("First Name,Last Name,Name", ',Smith,\"Brown, Jordan\"', ("Jordan", "Smith")),
])
def test_roster_name_formats(lecture, columns, values, expected):
    prof, cid = lecture["prof"], lecture["cid"]
    upload = {"file": ("r.csv", f"NetID,{columns}\nnew12345,{values}\n".encode())}
    path = f"/courses/{cid}/roster/import"
    preview = prof.post(path + "?preview=true", files=upload).json()
    assert preview["rows"][0]["name"] == " ".join(expected)
    assert prof.post(path, files=upload).json()["enrolled"] == 1
    user = next(e["user"] for e in prof.get(f"/courses/{cid}/roster").json()
                if e["user"]["net_id"] == "new12345")
    assert (user["first_name"], user["last_name"]) == expected

# --- question library, tags and portable archives ---------------------------------

def test_library_tags_permissions_and_poll_copy(lecture):
    prof, ann, cid = lecture["prof"], lecture["ann"], lecture["cid"]
    assert ann.get("/library").status_code == 403
    q = prof.post("/library/questions", json={"type": "free_text", "body_md": "Explain recursion",
        "tags": [" Lect  2.3 ", "lect 2.3", "Recursion"], "text_answer": "Self reference"}).json()
    assert q["tags"] == ["Lect 2.3", "Recursion"]
    assert prof.get("/library").json()["tags"] == ["Lect 2.3", "Recursion"]
    assert ann.patch(f"/questions/{q['id']}", json={"tags": ["Bad"]}).status_code == 404
    # Save a quick poll without moving or editing the original question or responses.
    poll = prof.post(f"/courses/{cid}/polls", json={"question_id": lecture["q"]["id"]}).json()
    assert prof.get(f"/courses/{cid}/polls").json()[0]["question"]["saved_to_bank"] is False
    assert ann.post(f"/polls/{poll['id']}/save-to-bank", json={}).status_code == 403
    saved = prof.post(f"/polls/{poll['id']}/save-to-bank", json={"tags": ["Lect 3.5"]})
    assert saved.status_code == 201
    copy = saved.json()
    assert copy["id"] != lecture["q"]["id"] and not copy["is_locked"]
    assert copy["copied_from_id"] == lecture["q"]["id"]
    assert prof.post(f"/polls/{poll['id']}/save-to-bank", json={}).status_code == 409
    # The polls list hides the save button for the person who saved, not for their colleagues.
    assert prof.get(f"/courses/{cid}/polls").json()[0]["question"]["saved_to_bank"] is True
    assert lecture["ta"].get(f"/courses/{cid}/polls").json()[0]["question"]["saved_to_bank"] is False
    assert ann.get(f"/courses/{cid}/polls").json()[0]["question"]["saved_to_bank"] is False
    assert ann.get(f"/polls/{poll['id']}").json()["question"]["tags"] == []
    assert prof.patch(f"/questions/{copy['id']}", json={"body_md": "Edited bank copy"}).status_code == 200
    original = prof.get(f"/polls/{poll['id']}").json()["question"]
    assert original["body_md"] == lecture["q"]["body_md"]
    assert original["bank_id"] is None
    assert prof.patch(f"/questions/{lecture['q']['id']}", json={"tags": ["Topic"]}).status_code == 200
    assert prof.patch(f"/questions/{lecture['q']['id']}", json={"body_md": "Changed"}).status_code == 400


def test_poll_saved_to_bank_flag_for_bank_questions(lecture):
    prof, cid = lecture["prof"], lecture["cid"]
    # Opened from a bank: the question keeps its bank_id, even when the bank isn't
    # the instructor's personal "My questions" bank.
    bank = prof.post("/banks", json={"name": "Course bank", "course_id": cid}).json()
    bank_q = prof.post("/questions", json={"type": "free_text", "body_md": "From a course bank",
                                           "bank_id": bank["id"]}).json()
    prof.post(f"/courses/{cid}/polls", json={"question_id": bank_q["id"]})
    assert prof.get(f"/courses/{cid}/polls").json()[0]["question"]["saved_to_bank"] is True
    # A quick poll written in lecture is not in any bank yet.
    prof.post(f"/courses/{cid}/polls/quick", json={"type": "free_text", "body_md": "Written in class"})
    assert prof.get(f"/courses/{cid}/polls").json()[0]["question"]["saved_to_bank"] is False


@pytest.mark.parametrize("tags", [[""], ["x" * 81], ["tag"] * 21, [3], "Lect 2.3"])
def test_question_tag_validation(lecture, tags):
    r = lecture["prof"].post("/library/questions", json={"type": "free_text", "body_md": "Question", "tags": tags})
    assert r.status_code == 422


def test_library_shared_visibility_and_private_access(app, lecture):
    prof, cid, ta = lecture["prof"], lecture["cid"], lecture["ta"]
    bank = prof.post("/banks", json={"name": "Shared", "course_id": cid}).json()
    prof.post("/questions", json={"type": "numeric", "body_md": "Shared question", "bank_id": bank["id"], "tags": ["Shared"]})
    prof.post("/library/questions", json={"type": "free_text", "body_md": "Private question"})
    assert [q["body_md"] for q in ta.get("/library").json()["questions"]] == ["Shared question"]
    outsider = login(app, "oth12345@uconn.edu", role="instructor")
    assert outsider.get("/library").json()["questions"] == []
    assert outsider.get(f"/banks/{bank['id']}/export").status_code == 404


def test_question_bank_archive_roundtrip_images_tags_and_dedup(app, lecture):
    import io
    import json
    import zipfile

    prof = lecture["prof"]
    image = prof.post("/media", files={"file": ("q.png", tiny_png())}).json()["id"]
    q = prof.post("/library/questions", json={"type": "mc_multi", "body_md": "Image question", "body_media_id": image,
        "explanation_media_id": image, "explanation_md": "Why", "tags": ["Lect 2.3", "Topic"],
        "options": [{"text_md": "Yes", "is_correct": True}, {"text_md": "No", "is_correct": False}]}).json()
    numeric = prof.post("/library/questions", json={"type": "numeric", "body_md": "Numeric", "numeric_answer": 2,
                                                   "numeric_tolerance": 0.1}).json()
    assert numeric["id"]
    archive = prof.get("/library/export")
    assert archive.status_code == 200 and archive.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        assert len([name for name in z.namelist() if name.startswith("images/")]) == 1
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["version"] == 1
    other = login(app, "oth12345@uconn.edu", role="instructor")
    upload = {"file": ("questions.zip", archive.content)}
    preview = other.post("/library/import?preview=true", files=upload)
    assert preview.json() == {"questions": 2, "images": 1, "tags": ["Lect 2.3", "Topic"]}
    assert other.get("/library").json()["questions"] == []
    result = other.post("/library/import", files=upload)
    assert result.json()["imported"] == 2
    imported = other.get("/library").json()["questions"]
    match = next(x for x in imported if x["body_md"] == q["body_md"])
    assert match["tags"] == q["tags"] and match["body_media_url"] == q["body_media_url"]
    assert [o["is_correct"] for o in match["options"]] == [True, False]
    assert not match["is_locked"]
    assert other.post("/library/import", files=upload).json() == {"imported": 0, "skipped": 2, "bank_id": result.json()["bank_id"]}
    assert lecture["ann"].get("/library/export").status_code == 403
    assert lecture["ann"].post("/library/import", files=upload).status_code == 403


@pytest.mark.parametrize("case", ["invalid-zip", "unsafe-path", "bad-version", "missing-image", "bad-tags", "bad-second-question"])
def test_question_archive_rejects_invalid_without_partial_import(lecture, case):
    import io
    import json
    import zipfile

    prof = lecture["prof"]
    before = prof.get("/library").json()
    question = {"type": "free_text", "body_md": "Valid", "tags": ["Lect 1"]}
    rows = [question]
    if case == "missing-image":
        question["body_image"] = "images/missing.png"
    if case == "bad-tags":
        question["tags"] = [42]
    if case == "bad-second-question":
        rows.append({"type": "mc_single", "body_md": "Broken", "options": []})
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": "huskypoll-question-bank", "version": 9 if case == "bad-version" else 1,
                                                 "questions": rows}))
        if case == "unsafe-path":
            z.writestr("../outside.png", tiny_png())
    data = b"not a zip" if case == "invalid-zip" else stream.getvalue()
    r = prof.post("/library/import", files={"file": ("x.zip", data)})
    assert r.status_code == 400, r.text
    assert prof.get("/library").json() == before


def test_library_import_deduplicates_across_existing_collections(lecture):
    prof = lecture["prof"]
    bank = prof.post("/banks", json={"name": "Existing semester"}).json()
    prof.post("/questions", json={"bank_id": bank["id"], "type": "free_text", "body_md": "Already saved",
                                 "text_answer": "An answer", "tags": ["Lect 2.3"]})
    data = prof.get("/library/export").content
    result = prof.post("/library/import", files={"file": ("x.zip", data)}).json()
    assert result["imported"] == 0 and result["skipped"] == 1
    assert len(prof.get("/library").json()["questions"]) == 1
