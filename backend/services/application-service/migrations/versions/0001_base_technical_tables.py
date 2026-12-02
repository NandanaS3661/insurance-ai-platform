"""Base: pgcrypto, set_updated_at(), shared technical tables (SDD §1.5.5, DC-02).

Revision ID: 0001
Revises:
"""

from alembic import op

from insurance_shared.common.technical_tables import BASE_DDL, BASE_DOWNGRADE_DDL, append_only_sql, run_sql_script

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_script(op.get_bind(), BASE_DDL)
    run_sql_script(op.get_bind(), append_only_sql("audit_events"))


def downgrade() -> None:
    run_sql_script(op.get_bind(), BASE_DOWNGRADE_DDL)
