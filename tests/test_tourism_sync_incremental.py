import asyncio
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.jobs import sync_tourism as sync_job
from app.jobs.sync_tourism import MARINE_DATA_URL, SEOUL, TourismSync
from app.repositories.activity import ActivityRepository
from app.repositories.course import CourseRepository
from app.repositories.me import MeRepository
from app.repositories.stamp_submission import StampSubmissionRepository
from app.repositories.stampbook import StampbookRepository


@pytest.mark.parametrize(
    ("hour", "minute", "args", "expected", "ran"),
    [
        (8, 29, [], "deferred_until_0830=1", False),
        (8, 30, [], "tourapi=1", True),
        (0, 42, ["--now"], "tourapi=1", True),
    ],
)
def test_sync_cli_respects_schedule_unless_run_now(
    monkeypatch, capsys, hour, minute, args, expected, ran
):
    @asynccontextmanager
    async def session():
        yield object()

    clock = SimpleNamespace(now=lambda tz: datetime(2026, 12, 5, hour, minute, tzinfo=tz))
    run = AsyncMock(return_value={"tourapi": 1})
    monkeypatch.setattr(sync_job, "datetime", clock)
    monkeypatch.setattr(sync_job, "SessionLocal", session)
    monkeypatch.setattr(TourismSync, "run", run)
    monkeypatch.setattr(sys, "argv", ["sync_tourism", *args])

    asyncio.run(sync_job.main())

    assert capsys.readouterr().out.strip() == expected
    assert run.await_count == int(ran)


def test_changed_list_updates_visible_rows_and_hides_showflag_zero(monkeypatch):
    monkeypatch.delenv("KAKAO_CLIENT_ID", raising=False)
    captured = {}
    day = datetime.now(SEOUL).date() - timedelta(days=1)

    class Sync(TourismSync):
        async def _pages(self, url, params):
            if url.endswith("/areaCode2"):
                return [{"code": "32", "name": "강원"}]
            if url.endswith("/areaBasedSyncList2"):
                assert params["modifiedtime"] == day.strftime("%Y%m%d")
                return [
                    {"contentid": "visible", "contenttypeid": "12", "title": "강원 관광지",
                     "addr1": "강원특별자치도 강릉시", "showflag": "1"},
                    {"contentid": "hidden", "contenttypeid": "12", "title": "숨긴 장소",
                     "addr1": "강원특별자치도 강릉시", "showflag": "0"},
                ]
            return []

    class Repository:
        async def sync_changes(self, source, rows, _at):
            captured["source"], captured["rows"] = source, rows
            return len(rows)

        async def hide_upstream_ids(self, source, ids):
            captured["hidden"] = source, ids

    result = asyncio.run(Sync(None, Repository(), "key")._tourapi_day(
        day, full=False,
    ))
    assert result == 1
    assert captured["rows"][0]["external_id"] == "visible"
    assert captured["rows"][0]["upstream_visible"] is True
    assert captured["hidden"] == ("tourapi", {"hidden"})


def test_full_tourapi_sync_fetches_festivals_before_optional_details(monkeypatch):
    monkeypatch.delenv("KAKAO_CLIENT_ID", raising=False)
    calls = []

    class Sync(TourismSync):
        async def _pages(self, url, _params):
            operation = url.rsplit("/", 1)[-1]
            calls.append(operation)
            return {
                "areaCode2": [{"code": "32", "name": "강원"}],
                "areaBasedSyncList2": [{"contentid": "place", "areacode": "32", "title": "장소"}],
                "searchFestival2": [{"contentid": "festival", "title": "축제"}],
            }[operation]

        async def _fill_hiking_routes(self, _places, _common):
            calls.append("hiking")

        async def _fill_homepages(self, _places, _common):
            calls.append("homepages")

    repository = SimpleNamespace(
        sync_source=AsyncMock(return_value=2), hide_upstream_ids=AsyncMock(),
    )
    day = datetime.now(SEOUL).date() - timedelta(days=1)
    result = asyncio.run(Sync(None, repository, "key")._tourapi_day(day, full=True))

    assert calls == ["areaCode2", "areaBasedSyncList2", "searchFestival2", "hiking", "homepages"]
    assert result == 2
    assert [row["external_id"] for row in repository.sync_source.await_args.args[1]] == ["place", "festival"]


def test_missed_dates_resume_after_failure(monkeypatch):
    monkeypatch.delenv("KAKAO_CLIENT_ID", raising=False)
    target = datetime.now(SEOUL).date() - timedelta(days=1)
    state = SimpleNamespace(last_success_date=target - timedelta(days=3))
    processed = []

    class Repository:
        session = None

        @asynccontextmanager
        async def begin_nested(self):
            yield

        async def sync_state(self, _source):
            return state

        async def record_sync(self, source, *, day, count):
            if source == "tourapi":
                state.last_success_date = day

        async def record_sync_error(self, *_args):
            pass

        async def commit(self):
            pass

        async def sports_dedup_candidates(self):
            return [], set()

        async def deactivate_activity_ids(self, _ids):
            return 0

    repository = Repository()
    repository.session = repository

    class Sync(TourismSync):
        fail = True

        async def _tourapi_day(self, day, *, full):
            assert not full
            processed.append(day)
            if self.fail and day == target - timedelta(days=1):
                raise ValueError("temporary failure")
            return 1

        async def _pages(self, _url, _params):
            return []

        async def _file_rows(self, _url):
            return []

    first = Sync(None, repository, "key")
    result = asyncio.run(first.run())
    assert result["tourapi_unavailable"] == 1
    assert state.last_success_date == target - timedelta(days=2)
    second = Sync(None, repository, "key")
    second.fail = False
    asyncio.run(second.run())
    assert processed == [target - timedelta(days=2), target - timedelta(days=1),
                         target - timedelta(days=1), target]
    assert state.last_success_date == target


def test_marine_sync_ignores_identical_csv_rows_but_rejects_conflicting_ids():
    item = {"시군": "고성군", "상호": "천진레저", "주소": "고성군 토성면 천진해변길 27"}

    class Repository:
        session = None

        @asynccontextmanager
        async def begin_nested(self):
            yield

        async def sync_state(self, source):
            if source == "tourapi":
                return SimpleNamespace(last_success_date=datetime.now(SEOUL).date())
            return None

        async def sync_source(self, source, rows, _at):
            if source == "gangwon_marine":
                self.marine_rows = rows
            return len(rows)

        async def record_sync(self, *_args, **_kwargs):
            pass

        async def record_sync_error(self, *_args):
            pass

        async def commit(self):
            pass

        async def sports_dedup_candidates(self):
            return [], set()

        async def deactivate_activity_ids(self, _ids):
            return 0

    class Sync(TourismSync):
        async def _pages(self, _url, _params):
            return []

        async def _file_rows(self, url):
            return self.marine_input if url == MARINE_DATA_URL else []

        async def _fill_locations(self, _rows):
            pass

    repository = Repository()
    repository.session = repository
    sync = Sync(None, repository, "key")
    sync.marine_input = [item, item.copy()]
    result = asyncio.run(sync.run())
    assert result["gangwon_marine"] == 1
    assert len(repository.marine_rows) == 1

    sync.marine_input = [item, item | {"시군": "속초시"}]
    result = asyncio.run(sync.run())
    assert result["gangwon_marine_unavailable"] == 1


def test_delta_upsert_preserves_unchanged_and_hidden_rows():
    changed = SimpleNamespace(external_id="changed", source_metadata={}, upstream_visible=False,
                              is_active=True)
    untouched = SimpleNamespace(external_id="untouched", source_metadata={},
                                upstream_visible=True, is_active=True)

    class Session:
        async def scalars(self, _query):
            return [changed, untouched]

        async def flush(self):
            pass

    repository = ActivityRepository(Session())
    asyncio.run(repository.sync_changes("tourapi", [{
        "external_id": "changed", "category": "event", "source_metadata": {},
    }], datetime(2026, 10, 1)))
    assert changed.upstream_visible is False
    assert untouched.is_active is True


def test_festival_refresh_does_not_override_previous_hide():
    class Sync(TourismSync):
        async def _pages(self, _url, _params):
            return [{"contentid": "event", "title": "행사", "contenttypeid": "15"}]

    rows = asyncio.run(Sync(None, None, "key")._festival_rows({}, "32", {}))
    assert "upstream_visible" not in rows[0]


def test_visibility_filters_keep_hidden_activities_out_of_queries():
    available = str(ActivityRepository._available())
    course = str(CourseRepository._visible_course())
    stampbook = str(StampbookRepository._catalog_status(1))
    assert "activities.upstream_visible IS true" in available
    assert "last_synced_at" not in available
    assert "activities.upstream_visible IS true" in course
    assert "activities.upstream_visible IS true" in stampbook

    class Result:
        def mappings(self):
            return self

        def all(self):
            return []

    class Session:
        statements = []

        async def execute(self, statement):
            self.statements.append(str(statement))
            return Result()

    session = Session()
    asyncio.run(MeRepository(session).saved_activities(1, offset=0, limit=20))
    asyncio.run(CourseRepository(session).itinerary(1))
    asyncio.run(StampSubmissionRepository(session).list_user(1))
    asyncio.run(StampSubmissionRepository(session).list_feed())
    assert len(session.statements) == 4
    assert all("activities.upstream_visible IS true" in sql for sql in session.statements)


def test_inactive_activities_remain_in_private_history_but_not_public_detail():
    class Result:
        def all(self):
            return []

        def mappings(self):
            return self

    class Session:
        statements = []

        async def scalar(self, statement):
            self.statements.append(str(statement))
            return None

        async def execute(self, statement):
            self.statements.append(str(statement))
            return Result()

    session = Session()
    asyncio.run(ActivityRepository(session).get(1))
    asyncio.run(MeRepository(session).activity_history(1, q=None, status=None, limit=20))
    asyncio.run(StampSubmissionRepository(session).list_user(1))

    detail, *history = session.statements
    assert "activities.is_active IS true" in detail
    assert all("activities.upstream_visible IS true" in sql for sql in history)
    assert all("activities.is_active IS true" not in sql for sql in history)


def test_deploy_does_not_fail_when_an_external_tourism_source_is_unavailable():
    workflow = Path(".github/workflows/deploy.yml").read_text(encoding="utf-8")
    assert "bash deploy/oci/deploy.sh" in workflow
    deploy = Path("deploy/oci/deploy.sh").read_text(encoding="utf-8")
    assert [line for line in deploy.splitlines() if line.startswith("sudo ")] == [
        "sudo -n /usr/bin/systemctl restart snupel-fastapi.service"
    ]
    assert "http://127.0.0.1:8001/api/health" in deploy


def test_incomplete_api_page_is_rejected():
    class Sync(TourismSync):
        async def _get(self, _url, _params):
            return {"response": {"body": {"items": {"item": []}, "totalCount": 2}}}

    with pytest.raises(ValueError, match="Incomplete page"):
        asyncio.run(Sync(None, None, "key")._pages("https://example.test", {}))


def test_api_page_without_total_count_is_rejected():
    class Sync(TourismSync):
        async def _get(self, _url, _params):
            return {"response": {"body": {"items": {"item": [{"id": 1}]}}}}

    with pytest.raises(ValueError, match="Missing totalCount"):
        asyncio.run(Sync(None, None, "key")._pages("https://example.test", {}))
