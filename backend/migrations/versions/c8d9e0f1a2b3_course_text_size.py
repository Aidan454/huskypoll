"""Add a per-course text size (percent) for the instructor view; 100 is the normal size.

Revision ID: c8d9e0f1a2b3
Revises: b3c4d5e6f7a8
"""
import sqlalchemy as sa
from alembic import op

revision = "c8d9e0f1a2b3"
down_revision = "b3c4d5e6f7a8"
branch_labels = None
depends_on = None

# SQLite rebuilds the whole courses table in batch mode, and the rename fails
# while a view still points at it. This is a frozen copy of the view in
# app/database/triggers.py as of this revision; it does not use text_size.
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


def upgrade():
    # Existing courses keep today's size (100%).
    op.execute("DROP VIEW IF EXISTS v_poll_scores")
    with op.batch_alter_table("courses") as batch:
        batch.add_column(sa.Column("text_size", sa.Integer(), nullable=False, server_default="100"))
        batch.create_check_constraint(op.f("ck_courses_text_size"), "text_size IN (100, 125, 150, 200)")
    op.execute(_V_POLL_SCORES.strip())


def downgrade():
    op.execute("DROP VIEW IF EXISTS v_poll_scores")
    with op.batch_alter_table("courses") as batch:
        batch.drop_constraint(op.f("ck_courses_text_size"), type_="check")
        batch.drop_column("text_size")
    op.execute(_V_POLL_SCORES.strip())
