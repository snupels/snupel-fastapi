import asyncio
import json
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError
from sqlalchemy.dialects import mysql

from app.deps.auth import LoginUser
from app.exceptions import ApiError
from app.jobs.sync_tourism import (
    TourismSync,
    duplicate_activity_ids,
    durunubi_item,
    in_gangwon,
    homepage_url,
    items,
    marine_facility_item,
    marine_item,
    olympic_sport_categories,
    oxygen_road_item,
    ski_golf_item,
    tourism_item,
    tourism_sport,
)
from app.models import (
    ActivityCategory,
    CollectedStamp,
    Course,
    CourseStamp,
    CourseTheme,
    SubmissionStatus,
)
from app.repositories.activity import ActivityRepository
from app.repositories.course import CourseRepository
from app.repositories.stamp_submission import StampSubmissionRepository
from app.schemas.course import CourseCreate, CoursePatch
from app.schemas.recommendation import (
    CourseRecommendationRequest,
    CourseRecommendationResponse,
    MissionGenerationRequest,
)
from app.schemas.activity import ActivityCreate, ActivityPatch
from app.schemas.stamp_submission import RejectSubmission, StampSubmissionCreate
from app.services.activity import ActivityService
from app.services.course import CourseService
from app.services.recommendation import RecommendationService
from app.services.stamp_submission import StampSubmissionService
from app.services.storage import MAX_UPLOAD_BYTES, ProofStorage
from app.services.weather import WeatherService, base_datetime, grid, weather_cache


def test_tourism_pagination_and_normalization():
    class Sync(TourismSync):
        async def _get(self, _url, params):
            batch = [{"id": 1}, {"id": 2}] if params["pageNo"] == 1 else [{"id": 3}]
            return {"response": {"body": {"items": {"item": batch}, "totalCount": 3}}}

    sync = Sync(None, None, "key")
    assert asyncio.run(sync._pages("url", {})) == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert items({"response": {"body": {"items": {"item": {"id": 1}}, "totalCount": 1}}}) == ([{"id": 1}], 1)
    assert items({"response": {"body": {"items": "", "totalCount": 0}}}) == ([], 0)

    place = {"contentid": "6", "title": "경포대", "addr1": "강원특별자치도 강릉시 경포로 365"}
    trail = {
        "routeIdx": "7",
        "crsKorNm": "해파랑길",
        "crsLat": "37.5",
        "crsLon": "128.2",
        "sigun": "강릉시",
    }
    assert in_gangwon(trail)
    assert tourism_item(place)["sigun"] == "강릉시"
    assert durunubi_item(trail)["sigun"] == "강릉시"
    assert durunubi_item(trail)["external_id"] == "7"


def test_tourapi_leports_are_normalized_as_sports_with_their_own_image():
    surf = tourism_item(
        {
            "contentid": "28",
            "contenttypeid": "28",
            "title": "양양 서핑학교",
            "addr1": "강원특별자치도 양양군 현남면",
            "cat2": "A0303",
            "cat3": "A03030100",
            "firstimage": "http://tong.visitkorea.or.kr/cms/resource/01/image.jpg",
        }
    )
    assert surf["category"] == "sports"
    assert surf["sport_name"] == "surfing"
    assert surf["representative_image_url"] == (
        "https://tong.visitkorea.or.kr/cms/resource/01/image.jpg"
    )
    assert surf["source_metadata"]["contenttypeid"] == "28"
    assert tourism_sport({"contenttypeid": "12", "title": "일반 관광지"}) is None


@pytest.mark.parametrize(
    "title",
    [
        "2018 평창동계올림픽대회 및 동계패럴림픽대회 기념관",
        "강릉올림픽뮤지엄",
    ],
)
def test_olympic_museums_are_normalized_as_legacy_sports(title):
    item = tourism_item(
        {
            "contentid": title,
            "contenttypeid": "14",
            "title": title,
            "addr1": "강원특별자치도 평창군 대관령면",
        }
    )
    assert item["category"] == "sports"
    assert item["sport_name"] == "olympic_legacy"
    assert item["source_metadata"]["sport_categories"] == ["olympic_legacy"]


@pytest.mark.parametrize(
    ("row", "sport_name"),
    [
        (
            {
                "contenttypeid": "28",
                "cat3": "A03021200",
                "title": "알펜시아리조트 스키장",
            },
            "ski",
        ),
        (
            {
                "contenttypeid": "28",
                "cat3": "A03022700",
                "title": "알펜시아 알파인코스터",
            },
            "trekking",
        ),
        (
            {"contenttypeid": "12", "title": "알펜시아리조트대관령스키역사관"},
            "olympic_legacy",
        ),
    ],
)
def test_olympic_venues_can_have_snow_and_legacy_categories(row, sport_name):
    item = tourism_item({"contentid": row["title"], **row})
    assert item["category"] == "sports"
    assert item["sport_name"] == sport_name
    assert item["source_metadata"]["sport_categories"] == [
        "snow",
        "olympic_legacy",
    ]
    assert olympic_sport_categories(row) == ["snow", "olympic_legacy"]


@pytest.mark.parametrize(
    "title",
    [
        "인터컨티넨탈 알펜시아 평창 리조트",
        "홀리데이인&스위트 알펜시아 평창",
    ],
)
def test_alpensia_accommodations_are_not_normalized_as_sports(title):
    item = tourism_item({"contentid": title, "contenttypeid": "32", "title": title})
    assert item["category"] == "tour"
    assert item["sport_name"] is None
    assert "sport_categories" not in item["source_metadata"]


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ({"contenttypeid": 28, "cat3": "A03021200", "title": "리조트"}, "ski"),
        ({"contenttypeid": 28, "cat3": "A03022700", "title": "옛길"}, "trekking"),
        ({"contenttypeid": "28", "cat2": "A0303", "title": "수상 체험장"}, "marine"),
        ({"contenttypeid": "28", "title": "평창 MTB 파크"}, "mtb"),
        ({"contenttypeid": "28", "cat2": "A0304", "title": "비행 체험"}, "aerial"),
    ],
)
def test_tourapi_leports_sport_classification(row, expected):
    assert tourism_sport(row) == expected


def test_wolmyeong_fishing_site_survives_tourism_sync():
    item = tourism_item(
        {
            "contentid": "2702189",
            "contenttypeid": "28",
            "cat3": "A03030500",
            "title": "월명낚시터",
        }
    )

    assert item["source_url"] == "https://www.wolmyeong.com/"


def test_verified_sports_sites_survive_tourism_sync():
    items = {
        "1744974": "https://www.mullegil.com/mullegil/web/",
        "131963": "http://www.yundaechun.com/",
        "2501905": "https://www.surfyy.com/",
        "250475": "https://www.sonohotelsresorts.com/snowyland",
        "3017802": "https://www.4seasonwl.co.kr/",
        "3017803": "https://www.beaversdock.com/",
        "3083085": "https://www.waterplayno1.com/",
        "2396259": "https://www.railtrip.co.kr/homepage/jeongdongjin/",
        "2710807": "http://www.lepovalley.com/index",
        "512033": "http://www.noonnara.com/",
        "898016": "https://www.alpensia.com/ski/main.do",
        "2774566": "http://www.ccmullegil.co.kr/",
        "3531540": "http://2018olympic.co.kr/",
    }
    for content_id, expected_url in items.items():
        item = tourism_item(
            {
                "contentid": content_id,
                "contenttypeid": "28",
                "cat3": "A03030200",
                "title": "스포츠 시설",
            }
        )
        assert item["source_url"] == expected_url


def test_tourapi_homepage_is_normalized_as_the_official_site():
    assert homepage_url(
        '<a href="https://sports.example.kr/reserve?a=1&amp;b=2" target="_blank">홈페이지</a>'
    ) == "https://sports.example.kr/reserve?a=1&b=2"
    assert homepage_url("홈페이지 없음") is None

    item = tourism_item(
        {
            "contentid": "sports-site",
            "contenttypeid": "28",
            "cat3": "A03030200",
            "title": "카누 체험장",
            "homepage": '<a href="https://sports.example.kr/">공식 사이트</a>',
        }
    )
    assert item["source_url"] == "https://sports.example.kr/"


def test_tourism_sync_fetches_detail_homepages_for_sports_only():
    calls = []

    class Sync(TourismSync):
        async def _get(self, url, params):
            calls.append((url, params))
            return {
                "response": {
                    "body": {
                        "items": {
                            "item": {
                                "homepage": '<a href="https://sports.example.kr/">바로가기</a>'
                            }
                        },
                        "totalCount": 1,
                    }
                }
            }

    rows = [
        {
            "contentid": "sports-site",
            "contenttypeid": "28",
            "cat3": "A03030200",
            "title": "카누 체험장",
        },
        {"contentid": "tour-site", "contenttypeid": "12", "title": "일반 관광지"},
    ]
    result = asyncio.run(
        Sync(None, None, "key")._fill_homepages(rows, {"MobileOS": "ETC"})
    )

    assert result[0]["homepage"].startswith("<a href=")
    assert "homepage" not in result[1]
    assert len(calls) == 1
    assert calls[0][0].endswith("/detailCommon2")
    assert calls[0][1]["contentId"] == "sports-site"


@pytest.mark.parametrize(
    "row",
    [
        {"contenttypeid": "28", "cat3": "A03021700", "title": "숲속 휴양지"},
        {"contenttypeid": "28", "cat2": "A0302", "title": "별빛 글램핑"},
        {"contenttypeid": "28", "cat2": "A0305", "title": "호수 카라반"},
    ],
)
def test_tourapi_camping_and_campgrounds_are_not_sports(row):
    item = tourism_item({"contentid": "camp", **row})
    assert item["category"] == "tour"
    assert item["sport_name"] is None


@pytest.mark.parametrize(
    "title",
    [
        "철원군 병영체험수련원",
        "태백시청소년수련관",
        "강원 숲체험교육원",
        "어성전 산림교육관",
        "철원청소년회관",
        "청소년활동센터",
        "자연 체험학습장",
    ],
)
def test_tourapi_training_and_education_facilities_are_not_sports(title):
    item = tourism_item(
        {
            "contentid": title,
            "contenttypeid": "28",
            "cat2": "A0302",
            "cat3": "A03020200",
            "title": title,
        }
    )
    assert item["category"] == "tour"
    assert item["sport_name"] is None


def test_tourism_sync_completely_excludes_requested_training_sites():
    class Sync(TourismSync):
        async def _pages(self, url, _params):
            if url.endswith("/areaCode2"):
                return [{"code": "32", "name": "강원"}]
            if url.endswith("/areaBasedSyncList2"):
                return [
                    {"contentid": "131167", "title": "철원청소년회관"},
                    {"contentid": "131169", "title": "강원 세계잼버리 수련장"},
                    {"contentid": "131471", "title": "어성전 산림교육관"},
                    {"contentid": "2534281", "title": "관동하키센터"},
                ]
            return []

    assert asyncio.run(Sync(None, None, "key")._load_places({}, "32")) == []


def test_activity_categories_require_sport_type_only_for_sports():
    assert ActivityCreate(category="tour").category == ActivityCategory.tour
    assert ActivityCreate(category="event").category == ActivityCategory.event
    assert ActivityCreate(category="sports", sport_name="hiking").sport_name == "hiking"
    with pytest.raises(ValueError):
        ActivityCreate(category="sports")
    with pytest.raises(ValueError):
        ActivityCreate(category="tour", sport_name="hiking")


def test_activity_category_update_cannot_keep_sport_type_on_non_sports():
    class Repository:
        async def get(self, _):
            return SimpleNamespace(category=ActivityCategory.sports, sport_name="hiking")

    with pytest.raises(ApiError):
        asyncio.run(ActivityService(Repository(), "Activity").update(1, ActivityPatch(category="event")))


def test_course_categories_require_sport_type_only_for_sports():
    assert CourseCreate(theme="healing").category == ActivityCategory.tour
    assert CourseCreate(theme="healing", category="event").category == ActivityCategory.event
    assert CourseCreate(theme="healing", category="sports", sport_name="hiking").sport_name == "hiking"
    with pytest.raises(ValueError):
        CourseCreate(theme="healing", category="sports")
    with pytest.raises(ValueError):
        CourseCreate(theme="healing", category="tour", sport_name="hiking")


def test_course_category_update_cannot_keep_sport_type_on_non_sports():
    class Repository:
        async def get(self, _item_id):
            return SimpleNamespace(category=ActivityCategory.sports, sport_name="hiking")

    with pytest.raises(ApiError):
        asyncio.run(CourseService(Repository(), "Course").update(1, CoursePatch(category="event")))


def test_tourism_sync_requests_durunubi_json():
    calls = []

    class Sync(TourismSync):
        async def _pages(self, url, params):
            calls.append((url, params))
            return [{"code": "32", "name": "강원"}] if url.endswith("/areaCode2") else []

        async def _file_rows(self, _url):
            return []

    from contextlib import asynccontextmanager

    class Repository:
        session = None

        async def sync_state(self, _source):
            return None

        @asynccontextmanager
        async def begin_nested(self):
            yield

        async def sync_source(self, *_):
            return 0

        async def record_sync(self, *_args, **_kwargs):
            pass

        async def record_sync_error(self, *_args):
            pass

        async def hide_upstream_ids(self, *_args):
            pass

        async def commit(self):
            pass

        async def sports_dedup_candidates(self):
            return [], set()

        async def deactivate_activity_ids(self, _ids):
            return 0

    repository = Repository()
    repository.session = repository
    asyncio.run(Sync(None, repository, "key").run())
    assert next(params for url, params in calls if "Durunubi" in url)["_type"] == "json"


def test_tourism_sync_fills_only_one_missing_location_value(monkeypatch):
    calls = []

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self.payload

    class Client:
        async def get(self, url, **kwargs):
            calls.append((url, kwargs))
            if "coord2address" in url:
                return Response(
                    {"documents": [{"road_address": {"address_name": "강원특별자치도 강릉시"}}]}
                )
            return Response({"documents": [{"x": "128.876", "y": "37.751"}]})

    monkeypatch.setenv("KAKAO_CLIENT_ID", "key")
    rows = [
        {"address": "강원특별자치도 양양군", "latitude": None, "longitude": None},
        {"address": None, "latitude": 37.7, "longitude": 128.8},
        {"address": None, "latitude": None, "longitude": None},
        {"address": "강원특별자치도 속초시", "latitude": 38.2, "longitude": 128.6},
        {"address": None, "latitude": 38.1, "longitude": None},
    ]

    result = asyncio.run(TourismSync(Client(), None, "key")._fill_locations(rows))

    assert (result[0]["latitude"], result[0]["longitude"]) == (
        Decimal("37.751"),
        Decimal("128.876"),
    )
    assert result[1]["address"] == "강원특별자치도 강릉시"
    assert result[2] == {"address": None, "latitude": None, "longitude": None}
    assert result[3] == {
        "address": "강원특별자치도 속초시",
        "latitude": 38.2,
        "longitude": 128.6,
    }
    assert result[4] == {"address": None, "latitude": 38.1, "longitude": None}
    assert len(calls) == 2


def test_sports_dedup_keeps_one_preferred_source_per_place_and_area():
    rows = [
        SimpleNamespace(
            id=1,
            source="gangwon_marine",
            place_name="롱비치 서프스쿨",
            sigun="양양군",
            address="양양군 현남면",
            representative_image_url=None,
            latitude=None,
            longitude=None,
        ),
        SimpleNamespace(
            id=2,
            source="gangwon_marine_facility",
            place_name="롱비치서프스쿨",
            sigun="양양군",
            address="강원도 양양군 현남면",
            representative_image_url=None,
            latitude=38.0,
            longitude=128.0,
        ),
        SimpleNamespace(
            id=3,
            source="tourapi",
            place_name="롱비치 서프스쿨",
            sigun="양양군",
            address="강원특별자치도 양양군 현남면",
            representative_image_url="https://tong.visitkorea.or.kr/image.jpg",
            latitude=38.0,
            longitude=128.0,
        ),
        SimpleNamespace(
            id=4,
            source="tourapi",
            place_name="롱비치 서프스쿨",
            sigun="강릉시",
            address="강원특별자치도 강릉시",
            representative_image_url=None,
            latitude=None,
            longitude=None,
        ),
    ]
    assert duplicate_activity_ids(rows) == {1, 2}


def test_sports_dedup_never_hides_activity_used_by_a_stamp():
    rows = [
        SimpleNamespace(
            id=id_,
            source=source,
            place_name="문암다이브리조트",
            sigun="고성군",
            address="강원도 고성군",
            representative_image_url=image,
            latitude=None,
            longitude=None,
        )
        for id_, source, image in (
            (10, "gangwon_marine", None),
            (11, "tourapi", "https://tong.visitkorea.or.kr/image.jpg"),
        )
    ]
    assert duplicate_activity_ids(rows, {10}) == {11}


def test_file_data_download_and_gangwon_sports_normalization():
    class Response:
        def __init__(self, *, text="", content=b""):
            self.text = text
            self.content = content

    class Sync(TourismSync):
        async def _download(self, url):
            if url == "page":
                return Response(text='{"contentUrl":"https://example.com/data.csv?a=1&amp;b=2"}')
            assert url == "https://example.com/data.csv?a=1&b=2"
            return Response(
                content="상호,주소\n파도서프,강원특별자치도 양양군".encode("cp949")
            )

    assert asyncio.run(Sync(None, None, "key")._file_rows("page")) == [
        {"상호": "파도서프", "주소": "강원특별자치도 양양군"}
    ]

    ski = ski_golf_item(
        {"업소명": "설원리조트", "주소": "강원특별자치도 평창군", "업태구분명": "스키장", "영업상태": "영업/정상"}
    )
    golf = ski_golf_item(
        {"업소명": "강원CC", "주소": "강원특별자치도 춘천시", "업태구분명": "골프장"}
    )
    marine = marine_item({"시군": "양양군", "상호": "파도서프", "주소": "강원특별자치도 양양군"})
    facility = marine_facility_item(
        {"시설 코드": "1", "시설 명": "해변센터", "업종": "해양레저", "위도": "38.1", "경도": "128.6", "시군구": "고성군"}
    )
    road = oxygen_road_item({"시도명": "강원특별자치도", "시군명": "철원군", "길명칭": "쇠둘레길", "걷는거리": "27km"})
    assert ski["sport_name"] == "ski" and ski["sigun"] == "평창군"
    assert golf["sport_name"] == "golf"
    assert marine["sport_name"] == "marine" and marine["sigun"] == "양양군"
    assert str(facility["latitude"]) == "38.1" and facility["sport_name"] == "marine"
    assert road["sport_name"] == "trekking" and road["source_metadata"]["distance"] == "27km"


def test_yongpyong_ski_resort_is_snow_and_olympic_legacy():
    yongpyong = ski_golf_item(
        {
            "업소명": "용평스키장",
            "주소": "강원특별자치도 평창군 대관령면",
            "업태구분명": "스키장",
            "영업상태": "영업/정상",
        }
    )
    yongpyong_golf = ski_golf_item(
        {
            "업소명": "용평 나인골프클럽",
            "주소": "강원특별자치도 평창군 대관령면",
            "업태구분명": "골프장",
        }
    )

    assert yongpyong["sport_name"] == "ski"
    assert yongpyong["source_metadata"]["sport_categories"] == [
        "snow",
        "olympic_legacy",
    ]
    assert "sport_categories" not in yongpyong_golf["source_metadata"]


def test_weather_grid_base_time_and_cache(monkeypatch):
    assert grid(37.5665, 126.9780) == (60, 127)
    assert base_datetime(datetime(2026, 7, 21, 1, 30)) == datetime(2026, 7, 20, 23)

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "response": {
                    "body": {
                        "items": {
                            "item": [
                                {"fcstDate": "20260721", "fcstTime": "1200", "category": "TMP", "fcstValue": "24"},
                                {"fcstDate": "20260721", "fcstTime": "1200", "category": "POP", "fcstValue": "30"},
                                {"fcstDate": "20260721", "fcstTime": "1200", "category": "SKY", "fcstValue": "3"},
                                {"fcstDate": "20260721", "fcstTime": "1200", "category": "PTY", "fcstValue": "0"},
                            ]
                        }
                    }
                }
            }

    class Client:
        calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def get(self, *_args, **_kwargs):
            Client.calls += 1
            return Response()

    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "key")
    monkeypatch.setattr("app.services.weather.httpx.AsyncClient", lambda **_: Client())
    weather_cache.clear()
    service = WeatherService()
    now = datetime(2026, 7, 21, 11, 30)
    first = asyncio.run(service.forecast(37.5665, 126.9780, now))
    second = asyncio.run(service.forecast(37.5665, 126.9780, now))
    assert first == second
    assert first["temperature_c"] == 24
    assert Client.calls == 1


def test_recommendation_uses_only_safe_candidates_and_validates_ai(monkeypatch, caplog):
    candidate = SimpleNamespace(
        id=4,
        place_name="설악산",
        category=ActivityCategory.sports,
        region="강원특별자치도",
        sigun="속초시",
        sport_name="hiking",
        summary="설악산의 대표 등산 코스",
        source_metadata={"duration_minutes": 90},
        latitude=38.1,
        longitude=128.4,
        recommendation_theme_match=True,
    )

    class Repository:
        async def recommendation_candidates(self, *_, **__):
            return [candidate]

    class Weather:
        async def forecast(self, *_):
            return {"sky": "clear"}

    captured = {}

    class Response:
        invalid = False

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "title": "설악산 힐링 코스",
                                    "description": "등산과 휴식을 잇는 코스입니다.",
                                    "stops": [
                                        {
                                            "activityId": 999 if self.invalid else 4,
                                            "reason": "fit",
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            }

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def post(self, _url, **kwargs):
            captured.update(kwargs["json"])
            return Response()

    monkeypatch.setenv("OPENROUTER_API_KEY", "secret")
    monkeypatch.setattr("app.services.recommendation.httpx.AsyncClient", lambda **_: Client())
    body = CourseRecommendationRequest(
        theme=CourseTheme.healing,
        region="강원특별자치도",
        sport="hiking",
        availableMinutes=120,
    )
    result = asyncio.run(RecommendationService(Repository(), Weather()).recommend(body))
    prompt = captured["messages"][1]["content"]
    assert result["title"] == "설악산 힐링 코스"
    assert result["description"] == "등산과 휴식을 잇는 코스입니다."
    assert result["activity_minutes"] == 90
    assert result["travel_minutes"] == 0
    assert result["total_estimated_minutes"] == 90
    assert result["stops"] == [{
        "activity_id": 4,
        "place_name": "설악산",
        "role": "activity",
        "address": None,
        "latitude": 38.1,
        "longitude": 128.4,
        "representative_image_url": None,
        "reason": "fit",
        "estimated_minutes": 90,
    }]
    assert result["legs"] == []
    assert result["used_ai"] is True
    assert result["match_score"] == 96
    assert "latitude" not in prompt and "longitude" not in prompt and "email" not in prompt
    assert "속초시" in prompt and "설악산의 대표 등산 코스" in prompt
    assert '"matchScore": 96' in prompt
    assert '"travelMinutesByCandidateId": {}' in prompt
    assert "ONE main sports experience" in captured["messages"][0]["content"]
    assert captured["provider"]["data_collection"] == "deny"
    assert captured["provider"]["sort"] == {"by": "latency", "partition": "none"}
    assert captured["models"] == [
        "deepseek/deepseek-chat-v3.1",
        "deepseek/deepseek-v3.1-terminus",
    ]
    assert captured["max_tokens"] == 600
    Response.invalid = True
    fallback = asyncio.run(RecommendationService(Repository(), Weather()).recommend(body))
    assert fallback["used_ai"] is False
    assert fallback["match_score"] == 96
    assert fallback["stops"][0]["activity_id"] == 4
    assert result.keys() == fallback.keys()
    assert result["stops"][0].keys() == fallback["stops"][0].keys()
    assert CourseRecommendationResponse.model_validate(result)
    assert CourseRecommendationResponse.model_validate(fallback)
    assert "OpenRouter recommendation fallback" in caplog.text


def test_recommendation_candidates_mark_theme_matches():
    candidate = SimpleNamespace(id=4)
    statements = []

    class Result:
        def all(self):
            return [(candidate, True, True)]

    class Session:
        async def execute(self, statement):
            statements.append(statement)
            return Result()

    result = asyncio.run(
        ActivityRepository(Session()).recommendation_candidates(
            "강원특별자치도",
            "양양군",
            "hiking",
            "healing",
            require_stamp=True,
            user_id=7,
        )
    )
    sql = str(
        statements[0].compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})
    )

    assert result == [candidate]
    assert candidate.recommendation_theme_match is True
    assert candidate.recommendation_sport_match is True
    assert "courses.theme = 'healing'" in sql
    assert "activities.sigun = '양양군'" in sql
    assert "passports.user_id = 7" in sql
    assert "collected_stamps" in sql
    assert "NOT (EXISTS" in sql
    assert sql.count("EXISTS") >= 2
    assert "ORDER BY" in sql and "DESC" in sql


def test_recommendation_keeps_stops_close_and_counts_travel(monkeypatch):
    def activity(item_id, category, sigun, latitude, longitude, sport=None):
        return SimpleNamespace(
            id=item_id,
            place_name=f"장소 {item_id}",
            category=category,
            region="강원특별자치도",
            sigun=sigun,
            sport_name=sport,
            summary=None,
            source_metadata=None,
            latitude=latitude,
            longitude=longitude,
            recommendation_theme_match=False,
            recommendation_sport_match=sport == "kayak",
        )

    candidates = [
        activity(1, ActivityCategory.sports, "춘천시", 37.8569, 127.6863, "kayak"),
        activity(2, ActivityCategory.tour, "춘천시", 37.8669, 127.6963),
        activity(3, ActivityCategory.sports, "인제군", 38.0690, 128.1713, "kayak"),
    ]

    class Repository:
        async def recommendation_candidates(self, *_, **__):
            return candidates

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    body = CourseRecommendationRequest(
        theme=CourseTheme.thrill,
        region="강원특별자치도",
        sport="kayak",
        availableMinutes=180,
    )
    result = asyncio.run(RecommendationService(Repository(), object()).recommend(body))

    assert [stop["activity_id"] for stop in result["stops"]] == [1, 2]
    assert result["activity_minutes"] + result["travel_minutes"] <= 180
    assert result["total_estimated_minutes"] == (
        result["activity_minutes"] + result["travel_minutes"]
    )
    assert result["legs"][0]["travel_minutes"] > 0
    assert result["used_ai"] is False


def test_recommendation_randomly_samples_a_weighted_candidate_pool(monkeypatch):
    candidates = [
        SimpleNamespace(
            id=item_id,
            place_name=f"장소 {item_id}",
            category=ActivityCategory.tour,
            region="강원특별자치도",
            sigun="강릉시",
            sport_name="walking" if item_id == 1 else None,
            summary="해변" if item_id in {3, 4} else None,
            source_metadata=None,
            starts_at=None,
            ends_at=None,
            latitude=37.75 + item_id / 1000,
            longitude=128.9,
            recommendation_theme_match=item_id in {1, 2},
        )
        for item_id in range(1, 13)
    ]
    seen_weights = []

    def choose_last(pool, *, weights, k):
        seen_weights.append(weights)
        assert k == 1
        return [pool[-1]]

    monkeypatch.setattr("app.services.recommendation.random.choices", choose_last)
    body = CourseRecommendationRequest(
        theme=CourseTheme.healing,
        region="강원특별자치도",
        availableMinutes=360,
    )

    selected = RecommendationService(object(), object())._coherent_candidates(candidates, body)

    assert [item.id for item in selected] == [1, 3, 4, *range(6, 13)]
    assert len(seen_weights) == 9
    assert seen_weights[1][0] > seen_weights[1][1]


def test_recommendation_applies_road_distance_factor():
    first = SimpleNamespace(id=1, latitude=37.75, longitude=128.9, sigun="강릉시")
    second = SimpleNamespace(id=2, latitude=38.05, longitude=128.9, sigun="강릉시")

    service = RecommendationService(object(), object())

    assert service._distance_km(first, second) > 40
    assert service._travel_minutes(first, second) is None


def test_recommendation_fallback_tries_each_route_start():
    def activity(item_id, latitude):
        return SimpleNamespace(
            id=item_id,
            place_name=f"해변 {item_id}",
            category=ActivityCategory.tour,
            region="강원특별자치도",
            sigun="강릉시",
            sport_name="walking",
            summary="해변",
            source_metadata=None,
            latitude=latitude,
            longitude=128.9,
            recommendation_theme_match=False,
        )

    anchor = activity(1, 37.7)
    south = activity(2, 37.5)
    north = activity(3, 37.9)
    body = CourseRecommendationRequest(
        theme=CourseTheme.healing,
        region="강원특별자치도",
        availableMinutes=360,
    )

    stops = RecommendationService(object(), object())._fallback([anchor, south, north], body)

    assert [stop["activity_id"] for stop in stops] == [2, 1, 3]


def test_recommendation_fallback_filters_weak_theme_matches(monkeypatch):
    def activity(item_id, name, latitude, metadata=None):
        return SimpleNamespace(
            id=item_id,
            place_name=name,
            category=ActivityCategory.tour,
            region="강원특별자치도",
            sigun="동해시",
            sport_name="walking" if item_id == 1 else None,
            summary=None,
            address=None,
            source_metadata=metadata,
            starts_at=None,
            ends_at=None,
            latitude=latitude,
            longitude=129.1,
            recommendation_theme_match=False,
            recommendation_sport_match=True,
        )

    candidates = [
        activity(1, "노봉해변", 37.58),
        activity(2, "도직해변", 37.59),
        activity(3, "바다호텔", 37.60, {"contenttypeid": "32"}),
        activity(4, "해변 해맞이 행사", 37.61, {"contenttypeid": "15"}),
    ]

    class Repository:
        async def recommendation_candidates(self, *_, **__):
            return candidates

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    body = CourseRecommendationRequest(
        theme=CourseTheme.photo_spot,
        region="강원특별자치도",
        availableMinutes=180,
    )
    result = asyncio.run(RecommendationService(Repository(), object()).recommend(body))

    assert [stop["activity_id"] for stop in result["stops"]] == [1, 2]


def test_recommendation_external_timeouts_use_fallback(monkeypatch):
    candidate = SimpleNamespace(
        id=1,
        place_name="노봉해변",
        category=ActivityCategory.tour,
        region="강원특별자치도",
        sigun="동해시",
        sport_name="walking",
        summary=None,
        address=None,
        source_metadata=None,
        latitude=37.58,
        longitude=129.1,
        recommendation_theme_match=False,
        recommendation_sport_match=True,
    )

    class Repository:
        async def recommendation_candidates(self, *_, **__):
            return [candidate]

    class Weather:
        async def forecast(self, *_):
            await asyncio.sleep(1)

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def post(self, *_args, **_kwargs):
            await asyncio.sleep(1)

    monkeypatch.setenv("OPENROUTER_API_KEY", "secret")
    monkeypatch.setattr("app.services.recommendation.WEATHER_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr("app.services.recommendation.AI_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr("app.services.recommendation.httpx.AsyncClient", lambda **_: Client())
    body = CourseRecommendationRequest(
        theme=CourseTheme.photo_spot,
        region="강원특별자치도",
        availableMinutes=120,
    )
    result = asyncio.run(RecommendationService(Repository(), Weather()).recommend(body))

    assert result["used_ai"] is False
    assert result["stops"][0]["activity_id"] == 1


def test_admin_mission_generation_persists_a_reviewable_draft():
    course = SimpleNamespace(id=9, is_published=False)

    class CourseRepository:
        async def create_generated_mission(self, body, stops):
            assert body.title == "설악산 힐링 미션"
            assert stops[0]["activity_id"] == 4
            return course

    service = RecommendationService(object(), object(), CourseRepository())

    async def recommend(_body, *, require_stamp):
        assert require_stamp is True
        return {
            "stops": [{"activity_id": 4, "reason": "fit", "estimated_minutes": 90}],
            "used_ai": True,
            "match_score": 96,
        }

    service.recommend = recommend
    body = MissionGenerationRequest(
        title="설악산 힐링 미션",
        theme=CourseTheme.healing,
        region="강원특별자치도",
        sport="hiking",
        availableMinutes=120,
    )
    result = asyncio.run(service.generate_mission(body))

    assert result["course"] is course
    assert result["used_ai"] is True


def test_generated_mission_links_ordered_stamps_and_stays_unpublished():
    class Result:
        def all(self):
            return [(4, 40), (5, 50)]

    class Session:
        def __init__(self):
            self.added = []

        async def execute(self, _statement):
            return Result()

        def add(self, row):
            self.added.append(row)

        async def flush(self):
            course = next((row for row in self.added if isinstance(row, Course)), None)
            if course is not None and course.id is None:
                course.id = 9

        async def refresh(self, _row):
            pass

    session = Session()
    body = MissionGenerationRequest(
        title="강원 스포츠 미션",
        theme=CourseTheme.thrill,
        region="강원특별자치도",
        sport="running",
        availableMinutes=120,
    )
    stops = [
        {"activity_id": 4, "estimated_minutes": 40},
        {"activity_id": 5, "estimated_minutes": 50},
    ]
    course = asyncio.run(CourseRepository(session).create_generated_mission(body, stops))

    links = [row for row in session.added if isinstance(row, CourseStamp)]
    assert course.is_published is False
    assert course.estimated_duration_minutes == 90
    assert [(link.stamp_id, link.position) for link in links] == [(40, 1), (50, 2)]


def test_stamp_submission_requires_owned_published_mission_and_prefix():
    class Repository:
        locks = []

        async def passport_id(self, user_id):
            assert user_id == 7
            return 1

        async def valid_target(self, *_, lock=False):
            self.locks.append(lock)
            return True

        async def collected(self, *_):
            return False

        async def pending(self, *_):
            return False

        async def create(
            self,
            passport_id,
            stamp_id,
            object_key,
            *,
            share_to_feed=False,
            feed_caption=None,
        ):
            return SimpleNamespace(
                id=1,
                passport_id=passport_id,
                stamp_id=stamp_id,
                object_key=object_key,
                share_to_feed=share_to_feed,
                feed_caption=feed_caption,
                status=SubmissionStatus.pending,
                reviewer_id=None,
                reviewed_at=None,
                rejection_reason=None,
                created_at=datetime(2026, 1, 1),
                updated_at=datetime(2026, 1, 1),
            )

    class Storage:
        validated = []

        def validate(self, object_key):
            self.validated.append(object_key)

        def proof_url(self, _):
            return "signed"

    service = StampSubmissionService(Repository(), Storage())
    user = LoginUser(7, "user@example.com")
    invalid = StampSubmissionCreate(
        passport_id=1, stamp_id=2, object_key="proofs/9/2/x.jpg"
    )
    with pytest.raises(ApiError) as error:
        asyncio.run(service.create(invalid, user))
    assert error.value.status == 400

    valid = StampSubmissionCreate(
        stamp_id=2, object_key="proofs/1/2/x.jpg"
    )
    result = asyncio.run(service.create(valid, user))
    assert result["status"] == SubmissionStatus.pending
    assert result["proof_url"] == "signed"
    assert result["share_to_feed"] is False
    assert service.repository.locks == [False, False, True]
    assert service.storage.validated == ["proofs/1/2/x.jpg"]


def test_stamp_submission_community_feed_is_approved_opt_in_and_anonymous():
    activity = SimpleNamespace(
        place_name="설악산 트레일 챌린지",
        sigun="속초시",
        sport_name="트레킹",
    )
    submission = SimpleNamespace(
        id=12,
        object_key="proofs/1/2/feed.jpg",
        feed_caption="정상에서 만나요!",
        share_to_feed=True,
        reviewed_at=datetime(2026, 5, 15),
    )
    author = SimpleNamespace(id=7, nickname=None, profile_image_key=None)

    class Repository:
        calls = []

        async def list_feed(
            self, *, owner_user_id=None, viewer_user_id=None, offset=0, limit=20
        ):
            self.calls.append((owner_user_id, viewer_user_id, offset, limit))
            return [(submission, activity, author)]

    class Storage:
        def proof_url(self, object_key):
            assert object_key == submission.object_key
            return "https://signed.example.com/feed.jpg"

    service = StampSubmissionService(Repository(), Storage())
    public = asyncio.run(service.list_feed(offset=20, limit=10))
    own = asyncio.run(
        service.list_feed(user=LoginUser(7, "private@example.com"), offset=0, limit=5)
    )

    assert public[0] == {
        "share_to_feed": True,
        "is_demo": False,
        "id": 12,
        "proof_url": "https://signed.example.com/feed.jpg",
        "proof_urls": ["https://signed.example.com/feed.jpg"],
        "caption": "정상에서 만나요!",
        "author_id": 7,
        "author_name": "강원 스포츠 탐험가",
        "author_profile_image_url": None,
        "place_name": "설악산 트레일 챌린지",
        "sigun": "속초시",
        "sport_name": "트레킹",
        "approved_at": datetime(2026, 5, 15),
        "like_count": 0,
        "comment_count": 0,
        "liked_by_me": False,
    }
    assert "private@example.com" not in str(public)
    assert service.repository.calls == [(None, None, 20, 10), (None, 7, 0, 5)]
    assert own == public


def test_feed_visibility_can_only_update_owned_submission():
    row = SimpleNamespace(id=5)

    class Repository:
        owned = None

        async def get_owned(self, item_id, user_id):
            assert (item_id, user_id) == (5, 7)
            return self.owned

        async def update_feed_visibility(self, owned, *, share_to_feed, feed_caption):
            owned.share_to_feed = share_to_feed
            owned.feed_caption = feed_caption
            return owned

    class Storage:
        def proof_url(self, _):
            return "signed"

    repository = Repository()
    service = StampSubmissionService(repository, Storage())
    from app.schemas.stamp_submission import FeedVisibilityUpdate
    body = FeedVisibilityUpdate(share_to_feed=True, feed_caption="공개합니다")
    user = LoginUser(7, "user@example.com")

    with pytest.raises(ApiError) as error:
        asyncio.run(service.update_feed_visibility(5, body, user))
    assert error.value.status == 404

    repository.owned = row
    row.passport_id = 1
    row.stamp_id = 2
    row.object_key = "proofs/1/2/x.jpg"
    row.status = SubmissionStatus.approved
    row.reviewer_id = 9
    row.reviewed_at = datetime(2026, 5, 15)
    row.rejection_reason = None
    row.created_at = datetime(2026, 5, 1)
    row.updated_at = datetime(2026, 5, 15)
    result = asyncio.run(service.update_feed_visibility(5, body, user))
    assert result["share_to_feed"] is True
    assert result["feed_caption"] == "공개합니다"


def test_stamp_submission_rejects_foreign_passport_and_pending_submission():
    class Repository:
        valid = False
        is_pending = False

        async def valid_target(self, *_, **__):
            return self.valid

        async def collected(self, *_):
            return False

        async def pending(self, *_):
            return self.is_pending

    class Storage:
        def upload(self, *_):
            raise AssertionError("upload must not be called")

    repository = Repository()
    service = StampSubmissionService(repository, Storage())
    body = SimpleNamespace(passport_id=1, stamp_id=2, content_type="image/jpeg")
    user = LoginUser(7, "user@example.com")

    with pytest.raises(ApiError) as error:
        asyncio.run(service.upload_url(body, user))
    assert error.value.status == 404

    repository.valid = True
    repository.is_pending = True
    with pytest.raises(ApiError) as error:
        asyncio.run(service.upload_url(body, user))
    assert error.value.status == 409


def test_rejection_reason_is_trimmed_and_cannot_be_blank():
    assert RejectSubmission(reason="  사진이 행사와 무관합니다.  ").reason == "사진이 행사와 무관합니다."
    with pytest.raises(ValueError):
        RejectSubmission(reason="   ")


def test_proof_storage_validates_uploaded_object_metadata():
    class Client:
        metadata = {"ContentType": "image/jpeg", "ContentLength": 123}
        error = None

        def head_object(self, **_):
            if self.error:
                raise self.error
            return self.metadata

    storage = object.__new__(ProofStorage)
    storage.signed = None
    storage.local = None
    storage.bucket = "proofs"
    storage.client = Client()
    storage.validate("proofs/1/2/x.jpg")

    storage.client.metadata = {
        "ContentType": "image/jpeg",
        "ContentLength": MAX_UPLOAD_BYTES + 1,
    }
    with pytest.raises(ApiError) as error:
        storage.validate("proofs/1/2/large.jpg")
    assert error.value.status == 400

    storage.client.error = ClientError(
        {"Error": {"Code": "NoSuchKey", "Message": "missing"}}, "HeadObject"
    )
    with pytest.raises(ApiError) as error:
        storage.validate("proofs/1/2/missing.jpg")
    assert error.value.status == 400


@pytest.mark.parametrize(
    ("endpoint", "region", "expected_region"),
    [
        ("https://account.r2.cloudflarestorage.com", None, "auto"),
        ("https://namespace.compat.objectstorage.ap-tokyo-1.oci.customer-oci.com", "ap-tokyo-1", "ap-tokyo-1"),
    ],
)
def test_proof_storage_issues_presigned_put_for_s3_compatible_endpoint(
    monkeypatch, endpoint, region, expected_region
):
    monkeypatch.setenv("S3_BUCKET", "snupel-uploads")
    monkeypatch.setenv("S3_ENDPOINT_URL", endpoint)
    if region:
        monkeypatch.setenv("S3_REGION", region)
    else:
        monkeypatch.delenv("S3_REGION", raising=False)
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "test-secret")

    upload = ProofStorage().upload(1, 2, "image/png", 42)

    assert upload["method"] == "PUT"
    assert upload["fields"] == {}
    assert upload["headers"] == {"Content-Type": "image/png"}
    assert upload["object_key"].startswith("proofs/1/2/")
    assert upload["upload_url"].startswith(f"{endpoint}/snupel-uploads/proofs/1/2/")
    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in upload["upload_url"]
    assert f"%2F{expected_region}%2Fs3%2F" in upload["upload_url"]
    assert "X-Amz-SignedHeaders=content-length%3Bcontent-type%3Bhost" in upload["upload_url"]
    assert "x-amz-checksum" not in upload["upload_url"].lower()
    assert ProofStorage().profile_upload(7, "image/png", 42)["object_key"].startswith("profiles/7/")
    for size in (None, 0, MAX_UPLOAD_BYTES + 1):
        with pytest.raises(ApiError, match="Image size") as error:
            ProofStorage().upload(1, 2, "image/png", size)
        assert error.value.status == 400
    with pytest.raises(ApiError) as error:
        ProofStorage().upload(1, 2, "image/gif")
    assert error.value.status == 400


def test_proof_storage_preserves_form_policy_for_aws(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "snupel-uploads")
    monkeypatch.delenv("S3_ENDPOINT_URL", raising=False)
    monkeypatch.setenv("S3_REGION", "ap-northeast-2")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "test-secret")
    upload = ProofStorage().upload(1, 2, "image/png")
    assert upload["fields"]["Content-Type"] == "image/png"
    assert upload["fields"]["key"] == upload["object_key"]
    assert upload["fields"]["policy"]


def test_approving_submission_creates_collected_stamp():
    class Session:
        def __init__(self):
            self.added = []

        def add(self, row):
            self.added.append(row)

        async def flush(self):
            pass

        async def refresh(self, _row):
            pass

        async def scalar(self, _statement):
            return 1

    session = Session()
    repository = StampSubmissionRepository(session)

    async def not_collected(*_):
        return False

    repository.collected = not_collected
    row = SimpleNamespace(
        passport_id=1,
        stamp_id=2,
        status=SubmissionStatus.pending,
        reviewer_id=None,
        reviewed_at=None,
        rejection_reason=None,
    )
    asyncio.run(repository.approve(row, 7))
    assert isinstance(session.added[0], CollectedStamp)
    assert row.status == SubmissionStatus.approved
    assert row.reviewer_id == 7

    session = Session()
    repository = StampSubmissionRepository(session)

    async def already_collected(*_):
        return True

    repository.collected = already_collected
    asyncio.run(repository.approve(row, 7))
    assert session.added == []


def test_stamp_submission_review_is_locked_and_admin_query_joins_activity():
    statements = []

    class Result:
        def all(self):
            return []

    class Session:
        async def execute(self, statement):
            statements.append(statement)
            return Result()

        async def scalar(self, statement):
            statements.append(statement)
            return None

    repository = StampSubmissionRepository(Session())
    asyncio.run(repository.list_status(SubmissionStatus.pending))
    asyncio.run(repository.get(1))
    sql = [
        str(statement.compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True}))
        for statement in statements
    ]
    assert "JOIN stamps" in sql[0] and "JOIN activities" in sql[0]
    assert sql[1].endswith("FOR UPDATE")


def test_stamp_submission_cannot_be_reviewed_twice():
    class Repository:
        async def get(self, _):
            return SimpleNamespace(status=SubmissionStatus.rejected)

    service = StampSubmissionService(Repository(), object())
    with pytest.raises(ApiError) as error:
        asyncio.run(service.review(1, LoginUser(7, "admin@example.com")))
    assert error.value.status == 409


def test_course_itinerary_uses_position_and_activity_details():
    statements = []

    class Result:
        def mappings(self):
            return self

        def all(self):
            return []

    class Session:
        async def execute(self, statement):
            statements.append(statement)
            return Result()

    assert asyncio.run(CourseRepository(Session()).itinerary(7)) == []
    sql = str(
        statements[0].compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "JOIN stamps" in sql and "JOIN activities" in sql
    assert "course_stamps.course_id = 7" in sql
    assert "ORDER BY course_stamps.position, course_stamps.id" in sql


def test_course_itinerary_uses_stop_durations_and_course_total():
    class Repository:
        async def get(self, _item_id):
            return SimpleNamespace(
                id=7,
                title="강릉 스포츠 코스",
                description=None,
                category=ActivityCategory.sports,
                sport_name="running",
                theme=CourseTheme.thrill,
                recommended_companion="friends",
                estimated_duration_minutes=None,
            )

        async def itinerary(self, _item_id):
            base = {
                "position": 1,
                "stamp_id": 2,
                "activity_id": 3,
                "category": ActivityCategory.sports,
                "place_name": "강릉 종합운동장",
                "sport_name": "running",
                "address": "강릉시",
                "latitude": 37.7,
                "longitude": 128.8,
            }
            return [
                base | {"source_metadata": {"duration_minutes": 45}},
                base | {"position": 2, "stamp_id": 4, "activity_id": 5, "source_metadata": {}},
            ]

    result = asyncio.run(CourseService(Repository(), "Course").itinerary(7))

    assert result["estimated_duration_minutes"] == 105
    assert [stop["estimated_minutes"] for stop in result["stops"]] == [45, 60]
