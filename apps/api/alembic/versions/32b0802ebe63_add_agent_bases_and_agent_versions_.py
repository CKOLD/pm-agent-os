"""add agent_bases and agent_versions (AgentDefinition v2)

Revision ID: 32b0802ebe63
Revises: 8446bd5ecc2b
Create Date: 2026-03-05 09:37:14.095907

"""
from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision = "32b0802ebe63"
down_revision = "8446bd5ecc2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The revision 3516d58727cb already creates both tables, with every index
    # but these. This one used to create the tables again, so setting up a new
    # database stopped here.
    op.create_index("ix_agent_bases_updated_at", "agent_bases", ["updated_at"], if_not_exists=True)
    op.create_index("ix_agent_versions_status", "agent_versions", ["status"], if_not_exists=True)
    op.create_index("ix_agent_versions_created_at", "agent_versions", ["created_at"], if_not_exists=True)


def downgrade() -> None:
    op.drop_index("ix_agent_versions_created_at", table_name="agent_versions", if_exists=True)
    op.drop_index("ix_agent_versions_status", table_name="agent_versions", if_exists=True)
    op.drop_index("ix_agent_bases_updated_at", table_name="agent_bases", if_exists=True)
