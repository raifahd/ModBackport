"""Record author-approved JAR source recovery requests."""
import sqlalchemy as sa
from alembic import op

revision = "0004_source_recovery"
down_revision = "0003_source_build"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inspection_jobs", sa.Column("recovery_requested", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("inspection_jobs", "recovery_requested")
