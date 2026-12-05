"""answer key decides single- vs multi-select

Revision ID: b3c4d5e6f7a8
Revises: a2b3c4d5e6f7
Create Date: 2026-12-03 12:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3c4d5e6f7a8"
down_revision: str | Sequence[str] | None = "a2b3c4d5e6f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Frozen copies of the trigger before and after this revision (do not edit when
# app/database/triggers.py changes later). The answer key stays editable after a
# question has been polled, and it decides whether students get radio buttons
# (one correct answer) or checkboxes (several), so allow that one type change.
_OLD_TRIGGER = """
CREATE TRIGGER trg_questions_locked_no_edit
BEFORE UPDATE ON questions
WHEN OLD.is_locked = 1 AND (
       NEW.is_locked = 0
    OR NEW.type IS NOT OLD.type
    OR NEW.body_md IS NOT OLD.body_md
    OR NEW.body_media_id IS NOT OLD.body_media_id
)
BEGIN
    SELECT RAISE(ABORT, 'question is locked because it has been polled; copy it to make changes');
END"""

_NEW_TRIGGER = """
CREATE TRIGGER trg_questions_locked_no_edit
BEFORE UPDATE ON questions
WHEN OLD.is_locked = 1 AND (
       NEW.is_locked = 0
    OR (NEW.type IS NOT OLD.type
        AND NOT (OLD.type IN ('mc_single', 'mc_multi') AND NEW.type IN ('mc_single', 'mc_multi')))
    OR NEW.body_md IS NOT OLD.body_md
    OR NEW.body_media_id IS NOT OLD.body_media_id
)
BEGIN
    SELECT RAISE(ABORT, 'question is locked because it has been polled; copy it to make changes');
END"""


def upgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_questions_locked_no_edit")
    op.execute(_NEW_TRIGGER.strip())


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_questions_locked_no_edit")
    op.execute(_OLD_TRIGGER.strip())
