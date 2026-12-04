import asyncio

import httpx
import pytest

from app.jobs.sync_tourism import (
    MARINE_DATA_URL,
    MARINE_FACILITY_DATA_URL,
    OXYGEN_ROAD_DATA_URL,
    SKI_GOLF_DATA_URL,
    TourismSync,
)


@pytest.mark.parametrize(
    ("source", "path", "row"),
    [
        (
            SKI_GOLF_DATA_URL,
            "/api/3045451/v1/uddi:d293c815-7fbb-493d-b4aa-ab633f1f4a51",
            {"업소명": "설원리조트", "주소": "평창군", "업태구분명": "스키장", "영업상태": "영업"},
        ),
        (
            MARINE_DATA_URL,
            "/api/3045471/v1/uddi:6d7ebca1-79b7-49fd-8f4e-df0edc07dfc5",
            {"상호": "파도서프", "주소": "양양군", "시군": "양양"},
        ),
        (
            MARINE_FACILITY_DATA_URL,
            "/api/15111483/v1/uddi:e16ac283-544f-4259-945b-a5e6fb3026f1",
            {"시설 코드": 7, "시설 명": "해변", "업종": "해양레저", "주소": "양양",
             "위도": "38.1", "경도": "128.6"},
        ),
        (
            OXYGEN_ROAD_DATA_URL,
            "/api/3045500/v1/uddi:ec25b0d0-984a-4d87-bc39-cfc7fa1b39da",
            {"길명칭": "산소길", "시군명": "춘천시"},
        ),
    ],
)
def test_documented_odcloud_endpoints_collect_every_page(monkeypatch, source, path, row):
    monkeypatch.delenv("TOURISM_CSV_DIR", raising=False)
    requested_pages = []

    def serve(request):
        assert request.url.host == "api.odcloud.kr"
        assert request.url.path == path
        assert request.url.params["serviceKey"] == "sample+key=="
        assert request.url.params["returnType"] == "JSON"
        page = int(request.url.params["page"])
        requested_pages.append(page)
        return httpx.Response(200, json={
            "page": page, "perPage": 1, "totalCount": 2, "matchCount": 2,
            "currentCount": 1, "data": [row],
        })

    async def collect():
        async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
            return await TourismSync(client, None, " sample%2Bkey%3D%3D ")._file_rows(source)

    assert asyncio.run(collect()) == [row, row]
    assert requested_pages == [1, 2]


@pytest.mark.parametrize(
    "defect",
    [
        {"page": 1},
        {"currentCount": 0},
        {"totalCount": 1, "matchCount": 1},
        {"data": [], "currentCount": 0},
        {"data": [{"시군": "양양", "명칭": "다른 자료", "연락처": ""}]},
    ],
)
def test_incomplete_or_different_odcloud_data_is_rejected(monkeypatch, defect):
    monkeypatch.delenv("TOURISM_CSV_DIR", raising=False)
    row = {"상호": "파도서프", "주소": "양양군", "시군": "양양"}

    class Sync(TourismSync):
        async def _get(self, _url, params):
            page = params["page"]
            result = {"page": page, "perPage": 1, "totalCount": 2, "matchCount": 2,
                      "currentCount": 1, "data": [row]}
            return result | defect if page == 2 else result

    with pytest.raises(ValueError, match="file-data"):
        asyncio.run(Sync(None, None, "key")._file_rows(MARINE_DATA_URL))


@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp949"])
def test_operator_supplied_csv_uses_fixed_name_and_no_network(monkeypatch, tmp_path, encoding):
    monkeypatch.setenv("TOURISM_CSV_DIR", str(tmp_path))
    snapshot = tmp_path / "3045471.csv"
    snapshot.write_text("시군,상호,주소\n양양군,파도서프,강원특별자치도 양양군\n", encoding=encoding)

    sync = TourismSync(None, None, "")
    assert asyncio.run(sync._file_rows(MARINE_DATA_URL)) == [
        {"시군": "양양군", "상호": "파도서프", "주소": "강원특별자치도 양양군"}
    ]
    snapshot.write_text("시군,상호,주소\n양양군,파도서프\n", encoding=encoding)
    with pytest.raises(ValueError, match="Incomplete file-data CSV"):
        asyncio.run(sync._file_rows(MARINE_DATA_URL))
    snapshot.unlink()
    with pytest.raises(FileNotFoundError):
        asyncio.run(sync._file_rows(MARINE_DATA_URL))
