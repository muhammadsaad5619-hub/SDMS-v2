"""add email column to users

Revision ID: d4b8e2f1a3c9
Revises: c3a1f0d92e18
Create Date: 2026-12-27 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd4b8e2f1a3c9'
down_revision = 'c3a1f0d92e18'
branch_labels = None
depends_on = None


def upgrade():
    # Step 1: Add nullable email column.
    op.add_column('users', sa.Column('email', sa.String(length=254), nullable=True))

    # Step 2: Backfill existing rows with <username>@placeholder.local.
    op.execute("UPDATE users SET email = username || '@placeholder.local' WHERE email IS NULL")

    # Step 3: Make the column NOT NULL now that every row has a value.
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.alter_column('email', nullable=False)

    # Step 4: Case-insensitive unique index.
    op.create_index('ix_users_email_lower', 'users', [sa.text('LOWER(email)')], unique=True)


def downgrade():
    op.drop_index('ix_users_email_lower', table_name='users')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('email')
