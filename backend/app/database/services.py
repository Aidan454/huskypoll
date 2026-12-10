"""Database operations the FastAPI routes will call.

Each function takes an open SQLAlchemy Session and does NOT commit: the caller
(one API request = one transaction) commits, which keeps write transactions
short - important with SQLite's single writer.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import secrets
from collections.abc import Iterable, Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, aliased

from .models import (
    MULTIPLE_CHOICE_TYPES,
    ROLE_RANK,
    TEXT_SIZES,
    USER_ROLES,
    Course,
    CourseInstructor,
    CourseQuestion,
    CourseReply,
    Enrollment,
    EventLog,
    LectureSession,
    Media,
    Poll,
    Question,
    QuestionBank,
    QuestionOption,
    Response,
    ResponseChoice,
    User,
    utcnow,
)

# Codes students type or scan; no 0/O/1/I/L to avoid misreads on a projector.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
STUDENT_ID_RE = re.compile(r"^\d{7,9}$")
NETID_RE = re.compile(r"^[a-z]{3}[0-9]{5}$")  # UConn NetID, e.g. abc12345 (matches models.NETID_GLOB)

# Emails allowed to log in (checked case-insensitively, stored lowercase):
#   firstname.lastname@uconn.edu            e.g. jonathan.smith@uconn.edu
#   firstname.middleinitial.lastname@...    e.g. jonathan.q.smith@uconn.edu
#   netid@uconn.edu                         e.g. abc12345@uconn.edu
# Name parts are letters, optionally joined by hyphens (mary-kate, smith-jones).
_NAME = r"[a-z]+(?:-[a-z]+)*"
LOGIN_EMAIL_RE = re.compile(
    rf"^(?:(?P<first>{_NAME})\.(?:(?P<middle>[a-z])\.)?(?P<last>{_NAME})|(?P<netid>[a-z]{{3}}[0-9]{{5}}))@uconn\.edu$"
)


class HuskyPollError(Exception):
    """A rule was broken (not enrolled, poll closed, ...). The API returns HTTP 400."""


class NotAllowed(HuskyPollError):
    """The user isn't allowed to do this (wrong role). The API returns HTTP 403."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _lower(value: str | None) -> str | None:
    value = _clean(value)
    return value.lower() if value else None


def _count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


def new_code(length: int = 6) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


def log_event(
    db: Session,
    event_type: str,
    *,
    user: User | None = None,
    course: Course | None = None,
    poll: Poll | None = None,
    ip_address: str | None = None,
    **details,
) -> EventLog:
    entry = EventLog(
        event_type=event_type,
        user_id=user.id if user else None,
        course_id=course.id if course else None,
        poll_id=poll.id if poll else None,
        ip_address=ip_address,
        details_json=details or None,
    )
    db.add(entry)
    return entry


# ---------------------------------------------------------------------------
# Users and login
# ---------------------------------------------------------------------------

def normalize_net_id(net_id: str | None) -> str | None:
    """Trim and lowercase a NetID; raise HuskyPollError if it isn't 3 letters + 5 digits."""
    value = _lower(net_id)
    if value is not None and not NETID_RE.match(value):
        raise HuskyPollError(f"'{str(net_id).strip()}' is not a valid NetID (3 letters followed by 5 numbers, e.g. abc12345)")
    return value


def is_valid_net_id(net_id: str | None) -> bool:
    return bool(net_id) and bool(NETID_RE.match(str(net_id).strip().lower()))


def find_user(
    db: Session,
    *,
    net_id: str | None = None,
    email: str | None = None,
    student_id: str | None = None,
) -> User | None:
    """Match by NetID, then student ID, then email (most to least reliable)."""
    for column, value in (
        (User.net_id, _lower(net_id)),
        (User.student_id, _clean(student_id)),
        (User.email, _lower(email)),
    ):
        if value:
            user = db.scalar(select(User).where(column == value))
            if user:
                return user
    return None


def find_or_create_user(
    db: Session,
    *,
    net_id: str | None = None,
    email: str | None = None,
    student_id: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> tuple[User, bool]:
    """Return (user, created). Fills in any identifiers the existing row is missing."""
    net_id, email, student_id = normalize_net_id(net_id), _lower(email), _clean(student_id)
    if not (net_id or email or student_id):
        raise HuskyPollError("need a NetID, email or student ID")

    user = find_user(db, net_id=net_id, email=email, student_id=student_id)
    created = user is None
    if created:
        # Two requests can try to create the same new account at the same moment
        # (a double-click, two tabs on a first login). "Insert unless it already
        # exists" lets the second one quietly use the account the first created.
        # (Not a savepoint: with Python's sqlite3 driver a savepoint can commit early.)
        result = db.execute(
            sqlite_insert(User)
            .values(net_id=net_id, email=email, student_id=student_id, created_at=utcnow())
            .on_conflict_do_nothing()
        )
        created = result.rowcount == 1
        user = find_user(db, net_id=net_id, email=email, student_id=student_id)
        if user is None:
            raise HuskyPollError("could not create the account")
    if not created:
        user.net_id = user.net_id or net_id
        user.email = user.email or email
        user.student_id = user.student_id or student_id
    user.first_name = _clean(first_name) or user.first_name
    user.last_name = _clean(last_name) or user.last_name
    db.flush()
    return user, created


def check_login_email(email: str | None) -> tuple[str, str | None]:
    """Validate a login email. Returns (email lowercased, NetID if the email is netid@uconn.edu)."""
    value = _lower(email)
    m = LOGIN_EMAIL_RE.match(value or "")
    if not m:
        raise HuskyPollError(
            "Only UConn emails can log in: firstname.lastname@uconn.edu, "
            "firstname.middleinitial.lastname@uconn.edu or netid@uconn.edu"
        )
    return value, m.group("netid")


def record_login(
    db: Session,
    *,
    email: str,
    net_id: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    student_id: str | None = None,
    ip_address: str | None = None,
) -> User:
    """Call after CAS/Entra authenticates someone. Links them to any roster row.

    Anyone whose email is firstname.lastname@, firstname.m.lastname@ or
    netid@uconn.edu may log in, and every logged-in user ends up with a NetID:
    the one UConn login supplies, or the one in a netid@uconn.edu email.
    """
    email, email_netid = check_login_email(email)
    net_id = normalize_net_id(net_id)
    if net_id and email_netid and net_id != email_netid:
        raise HuskyPollError(f"email {email} does not belong to NetID {net_id}")
    net_id = net_id or email_netid
    if not net_id:
        raise HuskyPollError(
            f"could not determine a NetID for {email}; UConn login must supply one "
            "(or log in with netid@uconn.edu)"
        )
    existing = find_user(db, email=email)
    if existing and existing.net_id and existing.net_id != net_id:
        raise HuskyPollError(f"email {email} already belongs to a different NetID")

    user, created = find_or_create_user(
        db, net_id=net_id, email=email, student_id=student_id, first_name=first_name, last_name=last_name
    )
    user.last_login_at = utcnow()
    log_event(db, "login", user=user, ip_address=ip_address, first_login=created)
    return user


# ---------------------------------------------------------------------------
# Courses, instructors, rosters
# ---------------------------------------------------------------------------

def promote(user: User, at_least: str) -> bool:
    """Raise a user's account role to at least `at_least` (never lowers it). Returns True if changed."""
    if ROLE_RANK[user.role or "guest"] < ROLE_RANK[at_least]:
        user.role = at_least
        return True
    return False


def set_role(db: Session, user: User, role: str, by: User | None = None) -> User:
    """Set a user's account role. `by` must be an admin (None = command line / system)."""
    if role not in USER_ROLES:
        raise HuskyPollError(f"role must be one of: {', '.join(USER_ROLES)}")
    if by is not None and not by.is_admin:
        raise NotAllowed("only an admin can change roles")
    if user.role == "admin" and role != "admin" and _count(db, User, User.role == "admin") == 1:
        raise HuskyPollError("HuskyPoll must keep at least one admin")
    old, user.role = user.role, role
    db.flush()
    log_event(db, "role_change", user=by, target_user_id=user.id, old=old, new=role)
    return user


def _check_text_size(text_size: int) -> None:
    if text_size not in TEXT_SIZES:
        raise HuskyPollError(f"text size must be one of: {', '.join(f'{v}%' for v in TEXT_SIZES)}")


def create_course(
    db: Session,
    creator: User,
    *,
    term: str,
    subject: str,
    catalog: str,
    title: str,
    text_size: int = 100,
) -> Course:
    if not creator.has_role_at_least("instructor"):
        raise NotAllowed("only instructors and admins can create courses")
    _check_text_size(text_size)
    course = Course(
        term=term.strip(),
        subject=subject.strip().upper(),
        catalog=catalog.strip().upper(),
        title=title.strip(),
        join_code=_unique_join_code(db),
        points_participation=1.0,
        created_by=creator.id,
        text_size=text_size,
    )
    course.instructors.append(CourseInstructor(user_id=creator.id, role="owner"))
    db.add(course)
    db.flush()
    log_event(db, "course_create", user=creator, course=course)
    return course


def _unique_join_code(db: Session) -> str:
    while True:
        code = new_code(6)
        if not db.scalar(select(Course.id).where(Course.join_code == code)):
            return code


def is_owner(db: Session, course: Course, user: User) -> bool:
    link = db.get(CourseInstructor, (course.id, user.id))
    return user.is_admin or (link is not None and link.role == "owner")


def archive_course(db: Session, course: Course, by: User) -> Course:
    """End-of-semester option 1: hide the course but keep everything (reversible)."""
    if not is_instructor(db, course, by):
        raise NotAllowed("only an instructor of this course can archive it")
    course.archived_at = utcnow()
    db.flush()
    log_event(db, "course_archive", user=by, course=course)
    return course


def unarchive_course(db: Session, course: Course, by: User) -> Course:
    if not is_instructor(db, course, by):
        raise NotAllowed("only an instructor of this course can restore it")
    course.archived_at = None
    db.flush()
    log_event(db, "course_unarchive", user=by, course=course)
    return course


def delete_course(db: Session, course: Course, by: User, *, delete_logs: bool = False) -> dict:
    """End-of-semester option 2: permanently delete a course. Cannot be undone.

    Deleted: the roster, instructor list, lecture sessions, polls, and every
    student answer in the course.
    Kept: question banks and questions (so they can be reused next semester),
    user accounts, and the event log - unless delete_logs=True, which also
    removes the course's log entries.

    Only the course owner (or an admin) may do this. Export participation grades first.
    """
    if not is_owner(db, course, by):
        raise NotAllowed("only the course owner can delete a course")

    # Count with queries, not loaded collections, so the numbers are always current.
    poll_ids = list(db.scalars(
        select(Poll.id).join(LectureSession).where(LectureSession.course_id == course.id)))
    summary = {
        "course_code": course.code,
        "students": _count(db, Enrollment, Enrollment.course_id == course.id),
        "sessions": _count(db, LectureSession, LectureSession.course_id == course.id),
        "polls": len(poll_ids),
        "responses": _count(db, Response, Response.poll_id.in_(poll_ids)) if poll_ids else 0,
    }
    if delete_logs:
        db.execute(delete(EventLog).where(EventLog.course_id == course.id))
        if poll_ids:
            db.execute(delete(EventLog).where(EventLog.poll_id.in_(poll_ids)))
    db.delete(course)
    db.flush()
    # Logged without a course link (the course no longer exists); the summary says what went.
    log_event(db, "course_delete", user=by, deleted_logs=delete_logs, **summary)
    return summary


def add_instructor(db: Session, course: Course, user: User, role: str = "instructor") -> CourseInstructor:
    promote(user, "ta" if role == "ta" else "instructor")
    link = db.get(CourseInstructor, (course.id, user.id))
    if link is None:
        link = CourseInstructor(course_id=course.id, user_id=user.id, role=role)
        db.add(link)
    else:
        link.role = role
    db.flush()
    return link


def is_instructor(db: Session, course: Course, user: User) -> bool:
    return db.get(CourseInstructor, (course.id, user.id)) is not None or user.is_admin


def enroll(
    db: Session, course: Course, user: User, *, source: str = "manual", section: str | None = None
) -> tuple[Enrollment, str]:
    """Add or re-activate a student. Returns (enrollment, 'added'|'reactivated'|'unchanged')."""
    promote(user, "student")
    enr = db.get(Enrollment, (course.id, user.id))
    if enr is None:
        enr = Enrollment(course_id=course.id, user_id=user.id, source=source, section=_clean(section))
        db.add(enr)
        outcome = "added"
    elif enr.status != "active":
        enr.status = "active"
        outcome = "reactivated"
    else:
        outcome = "unchanged"
    if section:
        enr.section = _clean(section)
    db.flush()
    return enr, outcome


def is_enrolled(db: Session, course: Course, user: User) -> bool:
    enr = db.get(Enrollment, (course.id, user.id))
    return enr is not None and enr.status == "active"


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------

def create_question(
    db: Session,
    author: User,
    *,
    type: str,
    body_md: str,
    options: Sequence[tuple[str, bool]] = (),
    bank: QuestionBank | None = None,
    tags: list[str] | None = None,
    explanation_md: str | None = None,
    text_answer: str | None = None,
    numeric_answer: float | None = None,
    numeric_tolerance: float | None = None,
    body_media_id: int | None = None,
    explanation_media_id: int | None = None,
) -> Question:
    """Create a question. `options` is [(text, is_correct), ...] for multiple choice.

    A quick in-lecture question can leave the answer out and have it added later.
    """
    if type in MULTIPLE_CHOICE_TYPES:
        if len(options) < 2:
            raise HuskyPollError("multiple-choice questions need at least two options")
        # One correct answer means radio buttons for students; several means checkboxes.
        type = "mc_multi" if sum(1 for _, ok in options if ok) > 1 else "mc_single"
    q = Question(
        author_id=author.id,
        bank_id=bank.id if bank else None,
        type=type,
        body_md=body_md,
        tags=tags or [],
        explanation_md=explanation_md,
        text_answer=text_answer,
        numeric_answer=numeric_answer,
        numeric_tolerance=numeric_tolerance,
        body_media_id=body_media_id,
        explanation_media_id=explanation_media_id,
    )
    q.options = [QuestionOption(position=i, text_md=t, is_correct=ok) for i, (t, ok) in enumerate(options)]
    db.add(q)
    db.flush()
    return q


def copy_question(db: Session, source: Question, author: User, bank: QuestionBank | None = None) -> Question:
    """Editable copy of a (possibly locked) question - for edits and for reuse in a new term."""
    q = Question(
        author_id=author.id,
        bank_id=(bank.id if bank else source.bank_id),
        type=source.type,
        tags=list(source.tags or []),
        body_md=source.body_md,
        body_media_id=source.body_media_id,
        explanation_md=source.explanation_md,
        explanation_media_id=source.explanation_media_id,
        text_answer=source.text_answer,
        numeric_answer=source.numeric_answer,
        numeric_tolerance=source.numeric_tolerance,
        copied_from_id=source.id,
    )
    q.options = [
        QuestionOption(position=o.position, text_md=o.text_md, media_id=o.media_id, is_correct=o.is_correct)
        for o in source.options
    ]
    db.add(q)
    db.flush()
    return q


def copy_bank(db: Session, source: QuestionBank, owner: User, *, name: str, course: Course | None = None) -> QuestionBank:
    """Copy a whole question bank, e.g. last semester's bank into this semester's course."""
    bank = QuestionBank(owner_id=owner.id, course_id=course.id if course else None, name=name,
                        description=source.description)
    db.add(bank)
    db.flush()
    for q in source.questions:
        copy_question(db, q, owner, bank=bank)
    return bank


def personal_bank_question_ids(db: Session, user: User) -> set[int]:
    """Question ids already in the user's personal "My questions" bank.

    Includes the bank questions themselves and the poll questions they were copied
    from, matching the duplicate check in POST /polls/{id}/save-to-bank. Read-only:
    it never creates the bank.
    """
    bank_id = db.scalar(select(QuestionBank.id).where(
        QuestionBank.owner_id == user.id, QuestionBank.course_id.is_(None),
        QuestionBank.name == "My questions").order_by(QuestionBank.id))
    if bank_id is None:
        return set()
    rows = db.execute(select(Question.id, Question.copied_from_id).where(Question.bank_id == bank_id)).all()
    return {qid for qid, _ in rows} | {source for _, source in rows if source is not None}


# ---------------------------------------------------------------------------
# Lecture sessions and polls
# ---------------------------------------------------------------------------

def get_or_create_session(
    db: Session, course: Course, *, on_date: dt.date | None = None, title: str | None = None
) -> LectureSession:
    """Today's lecture session for the course, auto-creating it on the first poll of the day."""
    on_date = on_date or dt.date.today()
    sess = db.scalar(
        select(LectureSession)
        .where(LectureSession.course_id == course.id, LectureSession.session_date == on_date)
        .order_by(LectureSession.id.desc())
    )
    if sess is None:
        sess = LectureSession(
            session_date=on_date,
            title=title or f"Lecture {on_date:%b %d}",
            started_at=utcnow(),
            is_auto=title is None,
        )
        course.sessions.append(sess)  # keeps course.sessions up to date in this session
        db.flush()
    return sess


def open_poll(
    db: Session,
    course: Course,
    question: Question,
    opened_by: User,
    *,
    lecture_session: LectureSession | None = None,
    show_results: bool = False,
    duration_seconds: int | None = 60,
) -> Poll:
    """Open a poll on a question (from a bank, or just created in lecture).

    The time limit defaults to one minute; pass duration_seconds=None for no timer.
    """
    if not is_instructor(db, course, opened_by):
        raise NotAllowed("only an instructor of this course can open polls")
    if course.archived_at is not None:
        raise HuskyPollError("this course is archived; restore it before opening polls")
    sess = lecture_session or get_or_create_session(db, course)
    if sess.course_id != course.id:
        raise HuskyPollError("lecture session belongs to another course")
    now = utcnow()
    poll = Poll(
        question_id=question.id,
        access_code=_unique_open_access_code(db),
        status="open",
        position=_count(db, Poll, Poll.session_id == sess.id),
        show_results=show_results,
        opened_by=opened_by.id,
        opened_at=now,
        duration_seconds=duration_seconds,
        closes_at=now + dt.timedelta(seconds=duration_seconds) if duration_seconds else None,
    )
    sess.polls.append(poll)
    db.flush()  # trigger locks the question here
    db.refresh(question)
    log_event(db, "poll_open", user=opened_by, course=course, poll=poll, question_id=question.id)
    return poll


def create_poll_set(
    db: Session,
    course: Course,
    questions: Sequence[Question],
    created_by: User,
    *,
    lecture_session: LectureSession | None = None,
    show_results: bool = False,
    duration_seconds: int | None = 60,
) -> list[Poll]:
    """Queue several questions in one lecture as draft polls, in the given order.

    The instructor then opens them one at a time with open_draft_poll(); each
    question is still its own poll, so grading and history work as usual. The
    time limit defaults to one minute; pass duration_seconds=None for no timer.
    """
    if not is_instructor(db, course, created_by):
        raise NotAllowed("only an instructor of this course can create polls")
    if course.archived_at is not None:
        raise HuskyPollError("this course is archived; restore it before opening polls")
    if not questions:
        raise HuskyPollError("choose at least one question")
    sess = lecture_session or get_or_create_session(db, course)
    if sess.course_id != course.id:
        raise HuskyPollError("lecture session belongs to another course")
    start = _count(db, Poll, Poll.session_id == sess.id)
    polls = [Poll(question_id=q.id, status="draft", position=start + i, show_results=show_results,
                  duration_seconds=duration_seconds)
             for i, q in enumerate(questions)]
    sess.polls.extend(polls)
    db.flush()
    log_event(db, "poll_set_create", user=created_by, course=course,
              poll_ids=[p.id for p in polls], question_ids=[q.id for q in questions])
    return polls


def open_draft_poll(db: Session, poll: Poll, opened_by: User) -> Poll:
    """Open the next question of a poll set. It reuses the access code of the
    question before it in the same lecture when that code is free, so students
    keep the code they already typed in."""
    course = poll.session.course
    if not is_instructor(db, course, opened_by):
        raise NotAllowed("only an instructor of this course can open polls")
    if course.archived_at is not None:
        raise HuskyPollError("this course is archived; restore it before opening polls")
    if poll.status != "draft":
        raise HuskyPollError("poll has already been opened")
    previous = db.scalar(
        select(Poll).where(Poll.session_id == poll.session_id, Poll.position < poll.position,
                           Poll.access_code.is_not(None))
        .order_by(Poll.position.desc())
    )
    code = previous.access_code if previous is not None else None
    if code is None or db.scalar(select(Poll.id).where(Poll.access_code == code, Poll.status == "open")):
        code = _unique_open_access_code(db)
    poll.access_code = code
    poll.status = "open"
    poll.opened_by = opened_by.id
    poll.opened_at = utcnow()
    poll.closes_at = (poll.opened_at + dt.timedelta(seconds=poll.duration_seconds) if poll.duration_seconds else None)
    db.flush()  # trigger locks the question here
    db.refresh(poll.question)
    log_event(db, "poll_open", user=opened_by, course=course, poll=poll, question_id=poll.question_id)
    return poll


def delete_draft_poll(db: Session, poll: Poll, user: User) -> None:
    """Remove a question from a poll set before it has been opened."""
    if not is_instructor(db, poll.session.course, user):
        raise NotAllowed("only an instructor of this course can change polls")
    if poll.status != "draft":
        raise HuskyPollError("only polls that have not been opened yet can be deleted")
    db.delete(poll)
    db.flush()


def _unique_open_access_code(db: Session) -> str:
    while True:
        code = new_code(5)
        if not db.scalar(select(Poll.id).where(Poll.access_code == code, Poll.status == "open")):
            return code


def close_poll(db: Session, poll: Poll, closed_by: User | None) -> Poll:
    if poll.status != "open":
        raise HuskyPollError("poll is not open")
    poll.status = "closed"
    poll.closed_at = utcnow()
    db.flush()
    log_event(db, "poll_close", user=closed_by, course=poll.session.course, poll=poll,
              responses=_count(db, Response, Response.poll_id == poll.id))
    return poll


def reopen_poll(db: Session, poll: Poll, reopened_by: User) -> Poll:
    """Open a closed poll again. Earlier answers are kept and students may change them.

    The poll keeps its access code unless another open poll is using it now.
    While it is open again it drops out of grades, answer keys are hidden from
    students again, and closing it re-counts it.
    """
    course = poll.session.course
    if not is_instructor(db, course, reopened_by):
        raise NotAllowed("only an instructor of this course can reopen polls")
    if course.archived_at is not None:
        raise HuskyPollError("this course is archived; restore it before reopening polls")
    if poll.status != "closed":
        raise HuskyPollError("only a closed poll can be reopened")
    code = poll.access_code
    if code is None or db.scalar(select(Poll.id).where(Poll.access_code == code, Poll.status == "open")):
        code = _unique_open_access_code(db)
    poll.access_code = code
    poll.status = "open"
    poll.closes_at = (utcnow() + dt.timedelta(seconds=poll.duration_seconds) if poll.duration_seconds else None)
    poll.closed_at = None
    db.flush()
    log_event(db, "poll_reopen", user=reopened_by, course=course, poll=poll,
              responses=_count(db, Response, Response.poll_id == poll.id))
    return poll


def extend_poll(db: Session, poll: Poll, user: User, seconds: int) -> Poll:
    """Add time to a timed poll. If it already closed, open it again first."""
    course = poll.session.course
    if not is_instructor(db, course, user):
        raise NotAllowed("only an instructor of this course can add time")
    if poll.duration_seconds is None and poll.closes_at is None:
        raise HuskyPollError("this poll has no timer")
    if poll.status == "closed":
        reopen_poll(db, poll, user)
        poll.closes_at = None  # add time from now instead of restarting the full limit
    base = max(utcnow(), poll.closes_at or utcnow())
    poll.closes_at = base + dt.timedelta(seconds=seconds)
    db.flush()
    log_event(db, "poll_extended", user=user, course=course, poll=poll, seconds=seconds)
    return poll


def find_open_poll_by_code(db: Session, access_code: str) -> Poll | None:
    return db.scalar(select(Poll).where(Poll.access_code == access_code.strip().upper(), Poll.status == "open"))


def find_poll_set_by_code(db: Session, access_code: str) -> Poll | None:
    """Between two questions of a poll set no poll is open, but the code is still
    valid: return the last closed question that has more questions queued after it."""
    queued = aliased(Poll)
    has_more = (select(queued.id)
                .where(queued.session_id == Poll.session_id, queued.status == "draft",
                       queued.position > Poll.position)
                .exists())
    return db.scalar(
        select(Poll).where(Poll.access_code == access_code.strip().upper(), Poll.status == "closed", has_more)
        .order_by(Poll.closed_at.desc()).limit(1)
    )


# ---------------------------------------------------------------------------
# Responses and grading
# ---------------------------------------------------------------------------

def grade(
    question: Question,
    option_ids: Iterable[int] = (),
    text_answer: str | None = None,
    numeric_answer: float | None = None,
) -> bool | None:
    """True/False if the question has an answer key, None if it does not."""
    if question.type in MULTIPLE_CHOICE_TYPES:
        correct = {o.id for o in question.options if o.is_correct}
        if not correct:
            return None
        return set(option_ids) == correct
    if question.type == "numeric":
        if question.numeric_answer is None:
            return None
        if numeric_answer is None:
            return False
        tol = question.numeric_tolerance or 0.0
        return math.isclose(numeric_answer, question.numeric_answer, rel_tol=0.0, abs_tol=max(tol, 1e-9))
    if question.type == "free_text":
        if not question.text_answer:
            return None
        return (text_answer or "").strip().casefold() == question.text_answer.strip().casefold()
    return None


def submit_response(
    db: Session,
    poll: Poll,
    student: User,
    *,
    option_ids: Sequence[int] = (),
    text_answer: str | None = None,
    numeric_answer: float | None = None,
    ip_address: str | None = None,
    require_enrollment: bool = True,
) -> Response:
    """Record (or replace) a student's answer. The returned row is the confirmation.

    require_enrollment=False lets someone who isn't on the roster answer (they joined
    with the poll's code). Their answer counts in the results but not in grades,
    which only cover the roster."""
    course = poll.session.course
    if poll.status != "open":
        raise HuskyPollError("this poll is closed")
    if poll.closes_at is not None and utcnow() >= poll.closes_at:
        raise HuskyPollError("time is up for this poll")
    if require_enrollment and not is_enrolled(db, course, student):
        raise NotAllowed("you are not on the roster for this course")

    q = poll.question
    valid = {o.id for o in q.options}
    if q.type in MULTIPLE_CHOICE_TYPES:
        if not option_ids or not set(option_ids) <= valid:
            raise HuskyPollError("choose one of the listed options")
        if q.type == "mc_single" and len(set(option_ids)) != 1:
            raise HuskyPollError("choose exactly one option")
    elif q.type == "numeric" and numeric_answer is None:
        raise HuskyPollError("enter a number")
    elif q.type == "free_text" and not _clean(text_answer):
        raise HuskyPollError("enter an answer")

    mine = select(Response).where(Response.poll_id == poll.id, Response.user_id == student.id)
    resp = db.scalar(mine)
    is_update = resp is not None
    if resp is None:
        # "Insert unless it already exists": a double-tapped Submit sends two requests at
        # once; the second then updates the row the first created instead of failing.
        now = utcnow()
        result = db.execute(sqlite_insert(Response).values(poll_id=poll.id, user_id=student.id,
                                                           submitted_at=now, updated_at=now)
                            .on_conflict_do_nothing())
        is_update = result.rowcount == 0
        resp = db.scalar(mine)
    resp.text_answer = _clean(text_answer) if q.type == "free_text" else None
    resp.numeric_answer = numeric_answer if q.type == "numeric" else None
    resp.is_correct = grade(q, option_ids, text_answer, numeric_answer)
    resp.choices.clear()
    db.flush()
    for oid in dict.fromkeys(option_ids):  # de-duplicate, keep order
        resp.choices.append(ResponseChoice(option_id=oid))
    db.flush()
    log_event(db, "response_update" if is_update else "response_submit", user=student, course=course,
              poll=poll, ip_address=ip_address)
    return resp


def regrade_poll(db: Session, poll: Poll) -> int:
    """Re-mark every response after the answer key was added or fixed. Returns count changed."""
    db.refresh(poll.question)
    changed = 0
    for resp in db.scalars(select(Response).where(Response.poll_id == poll.id)):
        new = grade(poll.question, [c.option_id for c in resp.choices], resp.text_answer, resp.numeric_answer)
        if new != resp.is_correct:
            resp.is_correct = new
            changed += 1
    db.flush()
    return changed


# ---------------------------------------------------------------------------
# Course management (used by the API)
# ---------------------------------------------------------------------------

def update_course(db: Session, course: Course, by: User, **changes) -> Course:
    """Change term / subject / catalog / title / text_size. Only keys that are passed are changed."""
    if not is_instructor(db, course, by):
        raise NotAllowed("only an instructor of this course can change it")
    for key in ("term", "subject", "catalog", "title"):
        if key in changes and changes[key] is not None:
            value = changes[key].strip()
            if not value:
                raise HuskyPollError(f"{key} cannot be empty")
            setattr(course, key, value.upper() if key in ("subject", "catalog") else value)
    if changes.get("text_size") is not None:
        _check_text_size(changes["text_size"])
        course.text_size = changes["text_size"]
    db.flush()
    log_event(db, "course_update", user=by, course=course, changes=sorted(changes))
    return course


def remove_instructor(db: Session, course: Course, user: User, by: User) -> None:
    if not is_owner(db, course, by):
        raise NotAllowed("only the course owner can remove instructors")
    link = db.get(CourseInstructor, (course.id, user.id))
    if link is None:
        raise HuskyPollError("that person is not an instructor of this course")
    if link.role == "owner" and _count(db, CourseInstructor, CourseInstructor.course_id == course.id,
                                       CourseInstructor.role == "owner") == 1:
        raise HuskyPollError("a course must keep at least one owner")
    db.delete(link)
    db.flush()
    log_event(db, "instructor_remove", user=by, course=course, removed_user_id=user.id)


def drop_student(db: Session, course: Course, user: User, by: User) -> Enrollment:
    """Mark a student dropped. Their past answers are kept."""
    enr = db.get(Enrollment, (course.id, user.id))
    if enr is None:
        raise HuskyPollError("that person is not on the roster")
    enr.status = "dropped"
    db.flush()
    log_event(db, "student_drop", user=by, course=course, dropped_user_id=user.id)
    return enr


def create_session(db: Session, course: Course, *, title: str, on_date: dt.date | None = None) -> LectureSession:
    """Manually create a lecture session (several per day are allowed)."""
    sess = LectureSession(session_date=on_date or dt.date.today(), title=title.strip(),
                          started_at=utcnow(), is_auto=False)
    course.sessions.append(sess)
    db.flush()
    return sess


def move_poll(db: Session, poll: Poll, target: LectureSession) -> Poll:
    """Organize polls manually: move a poll into another session of the same course."""
    if target.course_id != poll.session.course_id:
        raise HuskyPollError("can only move a poll to a session of the same course")
    poll.position = _count(db, Poll, Poll.session_id == target.id)
    poll.session = target
    db.flush()
    return poll


# ---------------------------------------------------------------------------
# Question editing
# ---------------------------------------------------------------------------

# Fields that stay editable after a question has been polled (answer key + explanation).
ANSWER_KEY_FIELDS = ("explanation_md", "explanation_media_id", "text_answer", "numeric_answer", "numeric_tolerance")
CONTENT_FIELDS = ("type", "body_md", "body_media_id", "bank_id", "tags")


def update_question(
    db: Session,
    q: Question,
    *,
    options: Sequence[tuple[str, bool]] | None = None,
    correct_option_ids: Sequence[int] | None = None,
    **changes,
) -> tuple[Question, int]:
    """Edit a question. Returns (question, number of responses re-marked).

    Unlocked: anything can change; `options` replaces all choices.
    Locked (already polled): only the answer key and explanation can change -
    for multiple choice, pass `correct_option_ids` to set which options are right.
    Changing the answer key of a polled question re-marks every response.
    """
    unknown = set(changes) - set(ANSWER_KEY_FIELDS) - set(CONTENT_FIELDS)
    if unknown:
        raise HuskyPollError(f"unknown field(s): {', '.join(sorted(unknown))}")
    if q.is_locked:
        blocked = [k for k in CONTENT_FIELDS if k in changes and k not in {"bank_id", "tags"}]
        if blocked or options is not None:
            raise HuskyPollError("this question has been polled, so its wording and choices are locked; "
                                 "copy it to make changes (the answer and explanation can still be edited)")

    for key, value in changes.items():
        setattr(q, key, value)
    if options is not None:
        if q.type in MULTIPLE_CHOICE_TYPES and len(options) < 2:
            raise HuskyPollError("multiple-choice questions need at least two options")
        q.options.clear()
        db.flush()
        q.options.extend(QuestionOption(position=i, text_md=t, is_correct=ok) for i, (t, ok) in enumerate(options))
    if correct_option_ids is not None:
        ids = set(correct_option_ids)
        if not ids <= {o.id for o in q.options}:
            raise HuskyPollError("correct_option_ids must be options of this question")
        for o in q.options:
            o.is_correct = o.id in ids
    if q.type in MULTIPLE_CHOICE_TYPES:
        if len(q.options) < 2:
            raise HuskyPollError("multiple-choice questions need at least two options")
        # Students see radio buttons for one correct answer and checkboxes for several,
        # so the stored type follows the answer key (also when editing a locked poll).
        q.type = "mc_multi" if sum(1 for o in q.options if o.is_correct) > 1 else "mc_single"
    if q.type != "numeric" and (q.numeric_answer is not None or q.numeric_tolerance is not None):
        q.numeric_answer = q.numeric_tolerance = None
    db.flush()

    regraded = 0
    if q.is_locked and (correct_option_ids is not None or any(k in changes for k in ANSWER_KEY_FIELDS)):
        regraded = regrade_question(db, q)
    return q, regraded


def regrade_question(db: Session, q: Question) -> int:
    return sum(regrade_poll(db, p) for p in db.scalars(select(Poll).where(Poll.question_id == q.id)))


def delete_question(db: Session, q: Question) -> None:
    if _count(db, Poll, Poll.question_id == q.id):
        raise HuskyPollError("this question has been polled and is part of students' history; it can't be deleted")
    db.delete(q)
    db.flush()


# ---------------------------------------------------------------------------
# Results and history
# ---------------------------------------------------------------------------

def poll_results(db: Session, poll: Poll) -> dict:
    """Counts for the live results view."""
    q = poll.question
    total = _count(db, Response, Response.poll_id == poll.id)
    result: dict = {"poll_id": poll.id, "status": poll.status, "responses": total}
    if q.type in MULTIPLE_CHOICE_TYPES:
        votes = dict(db.execute(
            select(ResponseChoice.option_id, func.count())
            .join(Response, Response.id == ResponseChoice.response_id)
            .where(Response.poll_id == poll.id)
            .group_by(ResponseChoice.option_id)
        ).all())
        result["options"] = [{"option_id": o.id, "position": o.position, "votes": votes.get(o.id, 0),
                              "is_correct": o.is_correct}
                             for o in q.options]
    else:
        col = Response.numeric_answer if q.type == "numeric" else func.lower(Response.text_answer)
        rows = db.execute(
            select(col, func.count()).where(Response.poll_id == poll.id).group_by(col)
            .order_by(func.count().desc()).limit(50)
        ).all()
        result["answers"] = [{"answer": a, "count": n} for a, n in rows]
    correct = _count(db, Response, Response.poll_id == poll.id, Response.is_correct.is_(True))
    result["correct"] = correct
    return result


def student_history(db: Session, user: User, course: Course) -> list[dict]:
    """Every poll in the course (newest first) with the student's answer.
    Open polls are included; their answer key is hidden by the API layer."""
    polls = db.scalars(
        select(Poll).join(LectureSession)
        .where(LectureSession.course_id == course.id, Poll.status != "draft")
        .order_by(LectureSession.session_date.desc(), Poll.position.desc())
    ).all()
    responses = {r.poll_id: r for r in db.scalars(
        select(Response).where(Response.user_id == user.id, Response.poll_id.in_([p.id for p in polls]))
    )} if polls else {}
    return [{"poll": p, "response": responses.get(p.id)} for p in polls]


# ---------------------------------------------------------------------------
# Media (uploaded / pasted images)
# ---------------------------------------------------------------------------

_IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"GIF87a", "image/gif", ".gif"),
    (b"GIF89a", "image/gif", ".gif"),
)
MAX_IMAGE_BYTES = 10 * 1024 * 1024


def detect_image_type(data: bytes) -> tuple[str, str]:
    """Return (mime type, extension) from the file's first bytes - never trust the upload's name."""
    for sig, mime, ext in _IMAGE_SIGNATURES:
        if data.startswith(sig):
            return mime, ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    raise HuskyPollError("only PNG, JPEG, GIF or WebP images can be uploaded")


def save_media(db: Session, data: bytes, uploaded_by: User, media_dir) -> Media:
    """Store an image on disk (named by its SHA-256, so re-uploads are de-duplicated)."""
    import hashlib
    from pathlib import Path

    if not data:
        raise HuskyPollError("the file is empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise HuskyPollError(f"images must be {MAX_IMAGE_BYTES // (1024 * 1024)} MB or smaller")
    mime, ext = detect_image_type(data)
    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Media).where(Media.sha256 == digest))
    if existing:
        return existing
    rel = Path(digest[:2]) / f"{digest}{ext}"
    path = Path(media_dir) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{secrets.token_hex(4)}.tmp")  # unique per request
    tmp.write_bytes(data)
    tmp.replace(path)
    # Insert unless it already exists: the same image uploaded twice at once (a double
    # paste) ends up as one row instead of an error. The file content is identical.
    db.execute(sqlite_insert(Media).values(sha256=digest, file_path=str(rel), mime_type=mime,
                                           size_bytes=len(data), uploaded_by=uploaded_by.id,
                                           created_at=utcnow()).on_conflict_do_nothing())
    return db.scalar(select(Media).where(Media.sha256 == digest))


# Lecture Q&A: only current members may read or contribute; archived courses are read-only.
def post_lecture_message(db: Session, session: LectureSession, by: User, body: str,
                        *, question: CourseQuestion | None = None) -> CourseQuestion | CourseReply:
    course = session.course
    if not (is_instructor(db, course, by) or is_enrolled(db, course, by)):
        raise NotAllowed("Only course members can post here.")
    if course.archived_at is not None:
        raise HuskyPollError("This course is archived. Its Q&A is read-only.")
    body = body.strip()
    if not 1 <= len(body) <= 2000:
        raise HuskyPollError("Enter a question or reply between 1 and 2,000 characters.")
    if question is not None and question.session_id != session.id:
        raise NotAllowed("That question does not belong to this lecture.")
    message = (CourseReply(question_id=question.id, author_id=by.id, body=body)
               if question is not None else CourseQuestion(course_id=course.id, session_id=session.id, author_id=by.id, body=body))
    db.add(message)
    db.flush()
    return message
