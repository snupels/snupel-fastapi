from datetime import datetime
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa


def test_sports_event_refresh_preserves_existing_event_ids_and_upstream_fields(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "sports_event_refresh", Path("alembic/versions/0056_sports_event_refresh.py")
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    events = sa.Table(
        "activities", metadata, sa.Column("id", sa.Integer(), primary_key=True),
        *[sa.Column(key, sa.Text()) for key in (
            "category", "source", "external_id", "region", "sigun", "place_name",
            "address", "source_url", "summary", "representative_image_url",
        )],
        sa.Column("starts_at", sa.DateTime()), sa.Column("ends_at", sa.DateTime()),
        sa.Column("metadata", sa.JSON()), sa.UniqueConstraint("source", "external_id"),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        connection.execute(events.insert().values(
            id=901, category="event", source="tourapi", external_id="1882134",
            starts_at=datetime(2027, 1, 16), ends_at=datetime(2027, 2, 14, 23, 59, 59),
            metadata={"imageAttribution": {"credit": "TourAPI"}, "curatedStartDate": "2027-01-16"},
        ))
        migration.upgrade()
        migration.upgrade()
        rows = connection.execute(sa.select(events).order_by(events.c.id)).mappings().all()
        cover_spec = importlib.util.spec_from_file_location(
            "official_event_covers", Path("alembic/versions/0057_official_event_covers.py")
        )
        covers = importlib.util.module_from_spec(cover_spec)
        cover_spec.loader.exec_module(covers)
        monkeypatch.setattr(covers, "op", Operations(MigrationContext.configure(connection)))
        covers.upgrade()
        covers.upgrade()
        covered_rows = connection.execute(sa.select(events).order_by(events.c.id)).mappings().all()
        trek_spec = importlib.util.spec_from_file_location(
            "cheorwon_trekking_cover", Path("alembic/versions/0058_cheorwon_trekking_cover.py")
        )
        trek_cover = importlib.util.module_from_spec(trek_spec)
        trek_spec.loader.exec_module(trek_cover)
        monkeypatch.setattr(trek_cover, "op", Operations(MigrationContext.configure(connection)))
        trek_cover.upgrade()
        refreshed = connection.execute(sa.select(events).where(events.c.id == 901)).mappings().one()

    assert len(rows) == 1 + len(migration.EVENTS)
    trek = rows[0]
    assert trek["id"] == 901 and trek["ends_at"] == datetime(2027, 2, 14, 23, 59, 59)
    assert trek["metadata"]["imageAttribution"] == {"credit": "TourAPI"}
    assert trek["metadata"]["eventType"] == "sports"
    assert refreshed["metadata"] == covered_rows[0]["metadata"] | {"eventCover": trek_cover.COVER}
    assert refreshed["starts_at"] == trek["starts_at"]
    assert [row["id"] for row in covered_rows] == [row["id"] for row in rows]
    for old, covered in zip(rows, covered_rows, strict=True):
        assert covered["representative_image_url"] == old["representative_image_url"]
        assert all(covered["metadata"][key] == value for key, value in old["metadata"].items())
        assert covered["metadata"]["eventCover"]["sourceUrl"].startswith("https://")
        assert covered["metadata"]["eventCoverDate"] == covered["starts_at"].date().isoformat()
    for row in rows[1:]:
        assert row["source"] == "official_gangwon"
        assert row["starts_at"] <= row["ends_at"]
        assert row["source_url"].startswith("https://")
        assert row["metadata"]["eventType"] == "sports"
        guide = row["metadata"]["participation"]
        assert guide["verifiedAt"] == "2026-12-20"
        if guide.get("opensAt") and guide.get("closesAt"):
            assert datetime.fromisoformat(guide["opensAt"]) < datetime.fromisoformat(guide["closesAt"])
    engine.dispose()
