"""Record authorized source adaptation requests."""
import sqlalchemy as sa
from alembic import op

revision = "0005_source_adaptation"
down_revision = "0004_source_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inspection_jobs", sa.Column("adaptation_requested", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("inspection_jobs", "adaptation_requested")
