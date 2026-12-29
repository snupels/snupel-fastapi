"""Show participants trekking at the Hantangang winter festival."""

from datetime import datetime

from alembic import op
import sqlalchemy as sa


revision = "0058_cheorwon_trekking_cover"
down_revision = "0057_official_event_covers"
branch_labels = None
depends_on = None

COVER = {
    "url": (
        "https://gcwcf.or.kr/data/file/w1_6_1/"
        "thumb-2eb8cc8f8e1d72a5fff573fc54f42c23_aPZK8sDI_eadd4d8ae9828970571ba319f58775a55c138239_1300x868.jpg"
    ),
    "sourceUrl": "https://gcwcf.or.kr/w1_6_1/40",
    "credit": "철원문화재단 공식 포토갤러리",
    "caption": "2025 철원 한탄강 얼음트레킹 현장",
    "kind": "photo",
}


def upgrade() -> None:
    connection = op.get_bind()
    activities = sa.table(
        "activities", sa.column("source", sa.String()), sa.column("external_id", sa.String()),
        sa.column("category", sa.String()), sa.column("starts_at", sa.DateTime()),
        sa.column("metadata", sa.JSON()),
    )
    edition = (
        activities.c.category == "event", activities.c.source == "tourapi",
        activities.c.external_id == "1882134",
        activities.c.starts_at >= datetime(2027, 1, 16),
        activities.c.starts_at < datetime(2027, 1, 17),
    )
    row = connection.execute(sa.select(activities.c.metadata).where(*edition)).one_or_none()
    if row is not None:
        metadata = row.metadata if isinstance(row.metadata, dict) else {}
        connection.execute(activities.update().where(*edition).values(
            metadata=metadata | {"eventCover": COVER, "eventCoverDate": "2027-01-16"},
        ))


def downgrade() -> None:
    # Keep the official gallery credit on this edition.
    pass
