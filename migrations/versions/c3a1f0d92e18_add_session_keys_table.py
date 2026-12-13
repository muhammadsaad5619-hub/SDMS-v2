"""add session_keys table

Revision ID: c3a1f0d92e18
Revises: be715e545147
Create Date: 2026-12-12 22:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3a1f0d92e18'
down_revision = 'be715e545147'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('session_keys',
        sa.Column('sid', sa.String(length=44), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('encrypted_data', sa.LargeBinary(), nullable=False),
        sa.Column('pending_2fa', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('last_seen', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('sid'),
    )
    op.execute("ALTER TABLE session_keys ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table('session_keys')
