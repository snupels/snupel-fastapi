from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import DefaultClause, MetaData, create_engine, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config.database import get_session
from app.main import app
from app.models import Activity, Course, CourseStamp, Stamp, StampCatalog


@pytest.fixture
def event_client(monkeypatch):
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    metadata = MetaData()
    for model in (Activity, Stamp, Course, CourseStamp, StampCatalog):
        table = model.__table__.to_metadata(metadata)
        if "updated_at" in table.c:
            table.c.updated_at.server_default = DefaultClause(text("CURRENT_TIMESTAMP"))
    metadata.create_all(engine)

    with Session(engine) as session:
        now = datetime.now(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
        earlier = now + timedelta(days=1)
        later = now + timedelta(days=2)
        last = now + timedelta(days=3)
        past = now - timedelta(days=1)
        session.add_all([
            Activity(id=1, category="event", place_name="날짜 미정 행사"),
            Activity(id=2, category="event", place_name="나중 행사", starts_at=last),
            Activity(id=3, category="event", place_name="이른 행사", starts_at=earlier, sport_name="러닝"),
            Activity(id=4, category="event", place_name="같은 날 행사", starts_at=earlier,
                     source_metadata={"eventType": "sports"}),
            Activity(id=5, category="event", place_name="중간 행사", starts_at=later),
            Activity(id=6, category="event", place_name="종료 행사", ends_at=past),
            Activity(id=7, category="event", place_name="비공개 종료 행사", ends_at=past,
                     upstream_visible=False),
            Activity(id=8, category="event", place_name="비활성 종료 행사", ends_at=past,
                     is_active=False),
            Activity(id=9, category="sports", place_name="종료 체험", ends_at=past),
        ])
        session.commit()

        statements = []

        class AsyncSessionAdapter:
            async def scalar(self, statement):
                return session.scalar(statement)

            async def execute(self, statement):
                statements.append(statement)
                return session.execute(statement)

        monkeypatch.setitem(app.dependency_overrides, get_session, AsyncSessionAdapter)
        with TestClient(app) as client:
            yield client, statements
    engine.dispose()


def test_ended_events_can_be_opened_by_id_only_if_visible(event_client):
    client, _ = event_client
    ended = client.get("/api/activities/6")
    assert ended.status_code == 200
    assert ended.json()["id"] == 6

    for hidden_id in (7, 8, 9):
        assert client.get(f"/api/activities/{hidden_id}").status_code == 404


def test_events_sort_before_pagination_and_keep_page_order(event_client):
    client, statements = event_client
    for page, expected in [(1, [3, 4]), (2, [5, 2]), (3, [1])]:
        response = client.get("/api/events", params={"page": page, "size": 2})
        assert response.status_code == 200
        assert [event["id"] for event in response.json()] == expected

    for statement in statements:
        sql = str(statement.compile(dialect=mysql.dialect()))
        assert sql.endswith("ORDER BY activities.starts_at IS NULL, activities.starts_at, activities.id")


def test_sports_only_filters_before_pagination_and_keeps_default_contract(event_client):
    client, _ = event_client
    for page, expected in [(1, [3]), (2, [4]), (3, [])]:
        response = client.get("/api/events", params={"sportsOnly": True, "page": page, "size": 1})
        assert response.status_code == 200
        assert [event["id"] for event in response.json()] == expected
    assert client.get("/api/events?sportsOnly=invalid").status_code in (400, 422)
    assert [event["id"] for event in client.get("/api/events?sportsOnly=false").json()] == [3, 4, 5, 2, 1]
