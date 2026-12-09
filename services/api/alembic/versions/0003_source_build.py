"""Record the owner's review and request to build the uploaded revision."""
from alembic import op
import sqlalchemy as sa

revision = "0003_source_build"
down_revision = "0002_source_compile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inspection_jobs", sa.Column("build_requested", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("inspection_jobs", "build_requested")
