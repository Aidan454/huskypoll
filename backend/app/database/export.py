"""Participation grade export.

Totals come from the v_poll_scores view (one row per active student x closed
poll). The grade file has one row per student and one column per lecture date
that had a closed poll:

    Username,W1-09-04-PART,W2-09-11-PART,...
    ABC12345,100,0,...

The Username is the student's NetID in capitals. Each PART column is 100 when
the student answered at least one poll on that date, and 0 when they answered
none. The W## prefix counts the first lecture of the course as week 1.

Each export is logged with the dates and section it included, so the export
dialog can show which dates were already downloaded (per section) and leave them
unticked. Pass `section` to include only students in that section.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
from collections.abc import Iterable

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .models import Course, EventLog, User
from .services import log_event


def _section(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def participation_sections(db: Session, course: Course) -> list[str]:
    """Sections on the active roster, sorted. Used by the export dialog."""
    return list(db.scalars(text("""
        SELECT DISTINCT e.section
        FROM enrollments e
        WHERE e.course_id = :cid AND e.status = 'active'
          AND e.section IS NOT NULL AND TRIM(e.section) != ''
        ORDER BY e.section COLLATE NOCASE
    """), {"cid": course.id}))


def participation_totals(
    db: Session, course: Course, start: dt.date | None = None, end: dt.date | None = None
) -> list[dict]:
    sql = text("""
        SELECT u.last_name, u.first_name, u.net_id, u.student_id, u.email,
               COUNT(v.poll_id)            AS polls,
               COALESCE(SUM(v.answered),0) AS answered,
               COALESCE(SUM(CASE WHEN v.is_correct = 1 THEN 1 ELSE 0 END),0) AS correct,
               COALESCE(SUM(v.points),0)   AS points,
               COALESCE(SUM(v.points_possible),0) AS points_possible,
               COUNT(DISTINCT v.session_date) AS days,
               COUNT(DISTINCT CASE WHEN v.answered = 1 THEN v.session_date END) AS days_answered
        FROM enrollments e
        JOIN users u ON u.id = e.user_id
        LEFT JOIN v_poll_scores v
               ON v.user_id = e.user_id AND v.course_id = e.course_id
              AND (:start IS NULL OR v.session_date >= :start)
              AND (:end   IS NULL OR v.session_date <= :end)
        WHERE e.course_id = :course_id AND e.status = 'active'
        GROUP BY u.id
        ORDER BY u.last_name COLLATE NOCASE, u.first_name COLLATE NOCASE, u.net_id
    """)
    return [dict(r._mapping) for r in db.execute(
        sql, {"course_id": course.id,
              "start": start.isoformat() if start else None,
              "end": end.isoformat() if end else None})]


def _as_date(value: dt.date | str) -> dt.date:
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(value)


def _first_lecture(db: Session, course: Course) -> dt.date | None:
    first = db.execute(text(
        "SELECT MIN(session_date) FROM lecture_sessions WHERE course_id = :cid"
    ), {"cid": course.id}).scalar()
    return _as_date(first) if first is not None else None


def _participation_dates(db: Session, course: Course) -> list[dt.date]:
    """Dates of lectures that have at least one closed poll, oldest first."""
    return [_as_date(d) for d in db.scalars(text("""
        SELECT DISTINCT s.session_date
        FROM lecture_sessions s JOIN polls p ON p.session_id = s.id
        WHERE s.course_id = :cid AND p.status = 'closed'
        ORDER BY s.session_date
    """), {"cid": course.id})]


def _participation_column(session_date: dt.date, first_lecture: dt.date) -> str:
    week = (session_date - first_lecture).days // 7 + 1
    return f"W{week}-{session_date.month:02d}-{session_date.day:02d}-PART"


def exported_dates(db: Session, course: Course, section: str | None = None) -> dict[dt.date, dt.datetime]:
    """Lecture dates already in a downloaded participation CSV -> when they were last exported.

    A full export (no section) covers every section. A section export only marks
    that section's dates, and a section export does not count as a full export.
    """
    wanted = _section(section)
    out: dict[dt.date, dt.datetime] = {}
    for entry in db.scalars(select(EventLog).where(
        EventLog.course_id == course.id, EventLog.event_type == "export_participation"
    ).order_by(EventLog.id)):
        details = entry.details_json or {}
        exported_section = _section(details.get("section"))
        if exported_section is not None and exported_section.lower() != (wanted or "").lower():
            continue
        for d in details.get("dates") or []:
            out[_as_date(d)] = entry.occurred_at
    return out


def participation_sessions(db: Session, course: Course, section: str | None = None) -> list[dict]:
    """The date columns available for the participation CSV, and when each was last exported."""
    first_lecture = _first_lecture(db, course)
    if first_lecture is None:
        return []
    exported = exported_dates(db, course, section)
    return [{"date": d, "column": _participation_column(d, first_lecture), "exported_at": exported.get(d)}
            for d in _participation_dates(db, course)]


def participation_csv(
    db: Session, course: Course, *, by: User | None = None, dates: Iterable[dt.date] | None = None,
    section: str | None = None,
) -> str:
    """Participation sheet: 100 per lecture date answered, 0 for no answers.

    Pass `dates` to include only those lecture dates and `section` to include
    only students in that section; omit them for every date and student.
    """
    section = _section(section)
    students = db.execute(text("""
        SELECT u.id, u.net_id
        FROM enrollments e JOIN users u ON u.id = e.user_id
        WHERE e.course_id = :cid AND e.status = 'active'
          AND (:section IS NULL OR LOWER(e.section) = LOWER(:section))
        ORDER BY u.last_name COLLATE NOCASE, u.first_name COLLATE NOCASE, u.net_id
    """), {"cid": course.id, "section": section}).all()

    first_lecture = _first_lecture(db, course)
    session_dates = _participation_dates(db, course)
    if dates is not None:
        wanted = set(dates)
        session_dates = [d for d in session_dates if d in wanted]

    answered = {
        (r.user_id, _as_date(r.session_date)): r.answered
        for r in db.execute(text("""
            SELECT v.user_id, v.session_date, MAX(v.answered) AS answered
            FROM v_poll_scores v
            WHERE v.course_id = :cid
            GROUP BY v.user_id, v.session_date
        """), {"cid": course.id})
    }

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Username"] + [_participation_column(d, first_lecture) for d in session_dates])
    for student in students:
        w.writerow([(student.net_id or "").upper()]
                    + ["100" if answered.get((student.id, d)) else "0" for d in session_dates])

    log_event(db, "export_participation", user=by, course=course,
              students=len(students), sessions=len(session_dates), section=section,
              dates=[d.isoformat() for d in session_dates])
    return buf.getvalue()
