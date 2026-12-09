"""Record opt-in Java compile checks for source inspections."""
from alembic import op
import sqlalchemy as sa

revision = "0002_source_compile"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inspection_jobs", sa.Column("compile_requested", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("inspection_jobs", "compile_requested")
