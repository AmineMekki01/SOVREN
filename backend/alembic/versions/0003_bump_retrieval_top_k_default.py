"""bump agent_settings.retrieval_top_k default from 5 to 10

Revision ID: 0003
Revises: 0002

Only changes the column's server_default, which applies to newly-created
rows going forward. Deliberately does not touch existing agent_settings
rows -- several agents already have this manually customized above the old
default (to 20), and a couple are still at the old default (5); neither
should be silently overwritten by this migration.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("agent_settings", "retrieval_top_k", server_default="10")


def downgrade() -> None:
    op.alter_column("agent_settings", "retrieval_top_k", server_default="5")
