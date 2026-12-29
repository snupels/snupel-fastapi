import asyncio
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.jobs import sync_tourism as sync_job
from app.jobs.sync_tourism import MARINE_DATA_URL, SEOUL, TourismSync, tourism_item
from app.repositories.activity import ActivityRepository
from app.repositories.course import CourseRepository
from app.repositories.me import MeRepository
from app.repositories.stamp_submission import StampSubmissionRepository
from app.repositories.stampbook import StampbookRepository


@pytest.mark.parametrize(
    ("upstream_end", "expected_end"),
    [
        ("20270124", datetime(2027, 1, 24, 23, 59, 59)),
        (None, datetime(2027, 1, 8, 23, 59, 59)),
    ],
)
def test_tourapi_event_remains_available_through_last_calendar_day(upstream_end, expected_end):
    event = tourism_item({
        "contentid": "winter-event",
        "title": "겨울 행사",
        "eventstartdate": "20270108",
        "eventenddate": upstream_end,
    }, category="event")

    assert event["starts_at"] == datetime(2027, 1, 8)
    assert event["ends_at"] == expected_end


@pytest.mark.parametrize(
    ("content_id", "homepage", "expected"),
    [
        (
            "1234567", None,
            "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=1234567",
        ),
        (
            "1234567", '<a href="https://organizer.example/event">홈페이지</a>',
            "https://organizer.example/event",
        ),
        ("invalid-id", None, None),
    ],
)
def test_tourapi_event_source_url_uses_homepage_or_numeric_catalog_id(content_id, homepage, expected):
    event = tourism_item({"contentid": content_id, "homepage": homepage}, category="event")

    assert event["source_url"] == expected


@pytest.mark.parametrize("license_type", [1, 3])
def test_tourapi_event_uses_original_image_with_attribution(license_type):
    original_url = "https://tong.visitkorea.or.kr/cms/resource/47/winter.jpg"
    event = tourism_item({
        "contentid": "1234567",
        "firstimage": original_url.replace("https://", "http://", 1),
        "firstimage2": "https://tong.visitkorea.or.kr/cms/resource/47/winter-thumb.jpg",
        "cpyrhtDivCd": f"Type{license_type}",
    }, category="event")

    assert event["representative_image_url"] == original_url
    assert event["source_metadata"]["imageType"] == "photo"
    assert event["source_metadata"]["imageAttribution"] == {
        "credit": "한국관광공사 TourAPI",
        "sourceUrl": original_url,
        "license": f"공공누리 제{license_type}유형",
        "licenseUrl": f"https://www.kogl.or.kr/info/licenseType{license_type}.do",
        "reference": True,
    }


@pytest.mark.parametrize(
    ("license_code", "original_url"),
    [
        ("Type2", "https://tong.visitkorea.or.kr/cms/resource/47/winter.jpg"),
        ("Type4", "https://tong.visitkorea.or.kr/cms/resource/47/winter.jpg"),
        (None, "https://tong.visitkorea.or.kr/cms/resource/47/winter.jpg"),
        ("Type3", "https://photos.example/cms/resource/47/winter.jpg"),
        ("Type3", "https://tong.visitkorea.or.kr/archive/winter.jpg"),
        ("Type3", None),
    ],
)
def test_tourapi_event_rejects_images_without_licensed_official_original(license_code, original_url):
    event = tourism_item({
        "contentid": "1234567",
        "firstimage": original_url,
        "firstimage2": "https://tong.visitkorea.or.kr/cms/resource/47/winter-thumb.jpg",
        "cpyrhtDivCd": license_code,
    }, category="event")

    assert event["representative_image_url"] is None
    assert not {"imageType", "imageCaption", "imageAttribution"} & event["source_metadata"].keys()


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
                "searchFestival2": [{"contentid": "festival", "title": "축제", "lDongRegnCd": "51"}],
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


def test_festival_refresh_uses_legal_region_without_overriding_previous_hide():
    class Sync(TourismSync):
        async def _pages(self, url, params):
            assert url.endswith("/searchFestival2")
            assert params["lDongRegnCd"] == "51"
            assert "areaCode" not in params
            return [
                {"contentid": "event", "title": "행사", "lDongRegnCd": "51"},
                {"contentid": "hidden", "title": "숨긴 행사", "lDongRegnCd": 51},
                {"contentid": "outside", "title": "다른 지역 행사", "lDongRegnCd": "41",
                 "areacode": "32"},
                {"contentid": "unknown", "title": "지역 코드 없는 행사", "areacode": "32"},
            ]

    rows = asyncio.run(Sync(None, None, "key")._festival_rows({}, {"hidden": "0"}))

    assert [row["external_id"] for row in rows] == ["event", "hidden"]
    assert "upstream_visible" not in rows[0]
    assert rows[1]["upstream_visible"] is False


@pytest.mark.parametrize("same_edition", [True, False])
def test_tourapi_event_retains_organizer_guide_only_for_same_edition(same_edition):
    curated_start = datetime(2027, 1, 8)
    upstream_start = curated_start if same_edition else datetime(2028, 1, 7)
    organizer_fields = {
        "place_name": "공식 행사명",
        "summary": "확인된 현장 참여 안내",
        "address": "강원특별자치도 홍천군 주 행사장",
        "source_url": "https://organizer.example/event",
    }
    upstream_fields = {
        "place_name": "API 행사명",
        "summary": "API 행사 소개",
        "address": "강원특별자치도 홍천군 새 행사장",
        "source_url": "https://api.example/event",
    }
    organizer_metadata = {
        "curationSource": "official_organizer",
        "curatedStartDate": "2027-01-08",
        "officialSource": "공식 주최자",
        "participation": {"mode": "onsite", "status": "check"},
    }
    row = SimpleNamespace(
        external_id="1234567", starts_at=curated_start, source_metadata=organizer_metadata,
        **organizer_fields,
    )

    class Session:
        async def scalars(self, _query):
            return [row]

        async def flush(self):
            pass

    upstream_metadata = {"contenttypeid": "15"}
    asyncio.run(ActivityRepository(Session()).sync_changes("tourapi", [{
        "external_id": "1234567", "category": "event", "starts_at": upstream_start,
        "source_metadata": upstream_metadata, **upstream_fields,
    }], datetime(2026, 12, 5)))

    expected = organizer_fields if same_edition else upstream_fields
    assert {key: getattr(row, key) for key in expected} == expected
    assert row.starts_at == upstream_start
    assert row.source_metadata == (
        upstream_metadata | organizer_metadata if same_edition else upstream_metadata
    )


@pytest.mark.parametrize("same_edition", [True, False])
def test_tourapi_event_retains_selected_image_only_for_same_edition(same_edition):
    selected_url = "https://assets.sportspassport.kr/events/winter-photo.jpg"
    selected_metadata = {
        "eventCoverDate": "2027-01-08",
        "eventCover": {
            "url": "https://assets.sportspassport.kr/events/landscape.jpg",
            "sourceUrl": "https://photo.example/landscape",
        },
        "imageEventDate": "2027-01-08",
        "imageType": "photo",
        "imageCaption": "지난 축제의 얼음낚시 현장",
        "imageAttribution": {
            "credit": "지역 사진작가",
            "sourceUrl": "https://photo.example/winter-photo",
            "license": "CC BY 4.0",
            "licenseUrl": "https://creativecommons.org/licenses/by/4.0/",
            "reference": True,
        },
    }
    row = SimpleNamespace(
        external_id="1234567", source_metadata=selected_metadata,
        representative_image_url=selected_url,
    )

    class Session:
        async def scalars(self, _query):
            return [row]

        async def flush(self):
            pass

    upstream_url = "https://tong.visitkorea.or.kr/cms/resource/48/winter-festival.jpg"
    event = tourism_item({
        "contentid": row.external_id,
        "eventstartdate": "20270108" if same_edition else "20280107",
        "firstimage": upstream_url,
        "cpyrhtDivCd": "Type3",
    }, category="event")
    upstream_metadata = event["source_metadata"]
    asyncio.run(ActivityRepository(Session()).sync_changes("tourapi", [event], datetime(2026, 12, 5)))

    assert row.representative_image_url == (selected_url if same_edition else upstream_url)
    assert row.source_metadata == (
        upstream_metadata | selected_metadata if same_edition else upstream_metadata
    )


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
