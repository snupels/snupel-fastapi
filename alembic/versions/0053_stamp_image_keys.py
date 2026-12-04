"""Point catalog entries at the matching bundled SVG files."""

import csv
from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0053_stamp_image_keys"
down_revision = "0052_passport_tee_rewards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    manifest = Path(__file__).parents[2] / "app/static/stamps/manifest.csv"
    with manifest.open(encoding="utf-8-sig", newline="") as source:
        values = [
            {"region": row["RegionEn"], "sport": row["SportEn"], "key": f'stamps/{row["File"]}'}
            for row in csv.DictReader(source)
        ]
    op.get_bind().execute(text(
        "UPDATE stamp_catalog SET image_key = :key WHERE region_en = :region AND sport_en = :sport"
    ), values)


def downgrade() -> None:
    # Both revisions can use the corrected image paths.
    pass
