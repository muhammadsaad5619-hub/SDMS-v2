"""enable row level security

Revision ID: be715e545147
Revises: 0d75ab8c5c7d
Create Date: 2026-12-12 21:09:49.769471

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'be715e545147'
down_revision = '0d75ab8c5c7d'
branch_labels = None
depends_on = None


TABLES = ["users", "documents", "document_acl", "wrapped_keys", "audit_log"]


def upgrade():
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
