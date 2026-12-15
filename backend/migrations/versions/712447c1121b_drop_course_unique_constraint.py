"""drop course unique constraint

Revision ID: 712447c1121b
Revises: c8d9e0f1a2b3
Create Date: 2026-12-15 17:11:02.652528

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "712447c1121b"
down_revision: str | Sequence[str] | None = "c8d9e0f1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# SQLite rebuilds the whole courses table in batch mode, and the rename fails
# while a view still points at it. This is a frozen copy of the view in
# app/database/triggers.py as of this revision; it does not use the constraint.
_V_POLL_SCORES = """
CREATE VIEW v_poll_scores AS
SELECT
    e.course_id,
    e.user_id,
    s.id            AS session_id,
    s.session_date,
    p.id            AS poll_id,
    q.id            AS question_id,
    r.id            AS response_id,
    CASE WHEN r.id IS NULL THEN 0 ELSE 1 END AS answered,
    r.is_correct,
    CASE q.type
        WHEN 'numeric'   THEN q.numeric_answer IS NOT NULL
        WHEN 'free_text' THEN q.text_answer IS NOT NULL
        ELSE EXISTS (SELECT 1 FROM question_options o WHERE o.question_id = q.id AND o.is_correct = 1)
    END AS has_answer_key,
    (CASE WHEN r.id IS NULL THEN 0 ELSE c.points_participation END) AS points,
    c.points_participation AS points_possible
FROM enrollments e
JOIN courses c          ON c.id = e.course_id
JOIN lecture_sessions s ON s.course_id = e.course_id
JOIN polls p            ON p.session_id = s.id AND p.status = 'closed'
JOIN questions q        ON q.id = p.question_id
LEFT JOIN responses r   ON r.poll_id = p.id AND r.user_id = e.user_id
WHERE e.status = 'active'"""


def upgrade() -> None:
    """Allow multiple courses with the same term, subject and catalog."""
    op.execute("DROP VIEW IF EXISTS v_poll_scores")
    with op.batch_alter_table("courses") as batch:
        batch.drop_constraint(op.f("uq_courses_term_subject_catalog"), type_="unique")
    op.execute(_V_POLL_SCORES.strip())


def downgrade() -> None:
    """Restore the unique course identity rule."""
    op.execute("DROP VIEW IF EXISTS v_poll_scores")
    with op.batch_alter_table("courses") as batch:
        batch.create_unique_constraint(
            op.f("uq_courses_term_subject_catalog"), ["term", "subject", "catalog"]
        )
    op.execute(_V_POLL_SCORES.strip())
