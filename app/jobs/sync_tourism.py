import argparse
import asyncio
import csv
import hashlib
import io
import os
import re
import sys
from datetime import date as calendar_date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from html import unescape
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx

from app.config.database import SessionLocal
from app.config import admins
from app.repositories.activity import ActivityRepository
from app.services.mail import send_mail
from app.place_quality import display_address, gangwon_address_status

KOR_BASE = "https://apis.data.go.kr/B551011/KorService2"
DURUNUBI_URL = "https://apis.data.go.kr/B551011/Durunubi/courseList"
SKI_GOLF_DATA_URL = "https://www.data.go.kr/data/3045451/fileData.do"
MARINE_DATA_URL = "https://www.data.go.kr/data/3045471/fileData.do"
MARINE_FACILITY_DATA_URL = "https://www.data.go.kr/data/15111483/fileData.do"
OXYGEN_ROAD_DATA_URL = "https://www.data.go.kr/data/3045500/fileData.do"
ODCLOUD_API = "https://api.odcloud.kr/api"
GANGWON_FILE_DATASETS = {
    SKI_GOLF_DATA_URL: (
        "3045451", "uddi:d293c815-7fbb-493d-b4aa-ab633f1f4a51",
        {"업소명", "주소", "업태구분명", "영업상태"},
    ),
    MARINE_DATA_URL: (
        "3045471", "uddi:6d7ebca1-79b7-49fd-8f4e-df0edc07dfc5",
        {"상호", "주소", "시군"},
    ),
    MARINE_FACILITY_DATA_URL: (
        "15111483", "uddi:e16ac283-544f-4259-945b-a5e6fb3026f1",
        {"시설 코드", "시설 명", "업종", "주소", "위도", "경도"},
    ),
    OXYGEN_ROAD_DATA_URL: (
        "3045500", "uddi:ec25b0d0-984a-4d87-bc39-cfc7fa1b39da",
        {"길명칭", "시군명"},
    ),
}
KAKAO_ADDRESS_URL = "https://dapi.kakao.com/v2/local/search/address.json"
KAKAO_COORD_TO_ADDRESS_URL = "https://dapi.kakao.com/v2/local/geo/coord2address.json"
SEOUL = ZoneInfo("Asia/Seoul")
GANGWON_LEGAL_REGION_CODE = "51"
LEPORTS_CONTENT_TYPE = "28"
MOUNTAIN_CATEGORY_CODE = "A01010400"
# Existing TourAPI places explicitly requested for sports exploration.
REQUESTED_MOUNTAIN_IDS = {"127827", "2782911", "127305"}
EXCLUDED_LEPORTS_CODES = {"A03021700"}
EXCLUDED_TOURISM_CONTENT_IDS = {"131167", "131169", "131471", "2534281"}
EXCLUDED_LEPORTS_KEYWORDS = (
    "캠핑",
    "야영",
    "글램핑",
    "카라반",
    "수련원",
    "수련관",
    "교육원",
    "산림교육관",
    "연수원",
    "청소년회관",
    "청소년활동센터",
    "청소년문화의집",
    "체험학습장",
)
LEPORTS_CODE_SPORT = {
    "A03010200": "marine",
    "A03020500": "cycling",
    "A03020700": "golf",
    "A03021200": "ski",
    "A03021300": "skating",
    "A03021400": "snow_sledding",
    "A03021800": "climbing",
    "A03022200": "mtb",
    "A03022700": "trekking",
    "A03030100": "surfing",
    "A03030200": "kayak",
    "A03030300": "sailing",
    "A03030400": "scuba",
    "A03030500": "fishing",
    "A03030600": "fishing",
    "A03030700": "water_sports",
    "A03030800": "rafting",
    "A03040300": "paragliding",
    "A03050100": "multi_sports",
}
LEPORTS_KEYWORD_SPORT = (
    (("스노보드",), "snowboard"),
    (("스키", "눈썰매"), "ski"),
    (("스케이트", "빙상"), "skating"),
    (("서핑", "윈드서핑", "제트스키", "웨이크보드", "수상스키"), "surfing"),
    (("래프팅",), "rafting"),
    (("카약", "카누"), "kayak"),
    (("요트", "세일링"), "sailing"),
    (("스쿠버", "스노클"), "scuba"),
    (("골프",), "golf"),
    (("MTB", "산악자전거"), "mtb"),
    (("트레킹", "트래킹", "둘레길"), "trekking"),
    (("등산", "암벽", "클라이밍"), "climbing"),
    (("자전거", "사이클"), "cycling"),
    (("마라톤", "러닝"), "running"),
    (("패러글라이딩", "행글라이딩", "스카이다이빙"), "paragliding"),
)
SOURCE_PRIORITY = {
    "tourapi": 0,
    "durunubi": 1,
    "gangwon_marine_facility": 2,
    "gangwon_marine": 3,
    "gangwon_oxygen_road": 3,
    "gangwon_ski_golf": 3,
}
OFFICIAL_SPORT_URLS = {
    "131071": "https://www.samcheok.go.kr/tour.web",
    "131264": "https://www.plazacc.co.kr/plzcc/irsweb/golf2/main.do",
    "131271": "https://www.gn.go.kr/tour/sub02_01_03.do",
    "131299": "http://www.wellihillipark.com/snowpark",
    "131301": "https://www.sonohotelsresorts.com/skiboard",
    "131367": "http://www.parkvalley.co.kr",
    "131692": "https://www.samcheok.go.kr/tour.web",
    "131726": "https://hdcgolf.com/oakvalley/course",
    "131762": "http://www.yongpyong.co.kr/kor/golf/clubGuide/introduce.do",
    "131773": "https://www.cwg.go.kr/tour/contents.do?key=554",
    "131792": "https://phoenixhnr.co.kr/page/main",
    "131840": "http://www.alpsvalley.kr",
    "131867": "https://www.high1.com/golf/index.do",
    "131869": "https://www.high1.com/www/index.do",
    "131878": "http://www.oakvalley.co.kr",
    "131909": "http://www.blueknu.com",
    "131925": "https://www.paratv.co.kr",
    "131941": "http://www.dreamrafting.net",
    "131963": "http://www.yundaechun.com/",
    "1744974": "https://www.mullegil.com/mullegil/web/",
    "250473": "http://www.elysian.co.kr/main.asp",
    "250475": "https://www.sonohotelsresorts.com/snowyland",
    "3017802": "https://www.4seasonwl.co.kr/",
    "3017803": "https://www.beaversdock.com/",
    "3083085": "https://www.waterplayno1.com/",
    "506216": "http://koreals.co.kr/",
    "506241": "https://fantapia.qrsvc.kr/",
    "506252": "http://www.pointski.com/",
    "506532": "http://boardtrader.co.kr",
    "512033": "http://www.noonnara.com/",
    "512074": "http://www.겨울세상.com",
    "513482": "http://www.ski-911.com",
    "514521": "http://www.whitesports.co.kr",
    "802643": "https://tour.taebaek.go.kr/tour/go/go_nature?cid=256068&mode=read",
    "898016": "https://www.alpensia.com/ski/main.do",
    "1012186": "http://www.baugil.org",
    "1059957": "http://tour.ihc.go.kr/hb/portal/sub01_04",
    "1223212": "http://www.dh.go.kr/tour/",
    "1869883": "https://www.gn.go.kr/tour/sub01_01_01_03.do#anchor7",
    "1936389": "http://www.railbike.co.kr",
    "1947118": "https://www.railpark.co.kr/rail/rail1_01.php",
    "1965276": "http://www.choochoopark.com",
    "1991489": "http://www.paddler.co.kr",
    "2022311": "https://www.durunubi.kr/4-2-1-1-walk-mobility-view-detail.do?crs_idx=T_CRS_MNG0000003954",
    "2357514": "https://www.cwg.go.kr/tour/contents.do?key=1822",
    "2394618": "http://www.raft.co.kr/",
    "2396259": "https://www.railtrip.co.kr/homepage/jeongdongjin/",
    "2501905": "https://www.surfyy.com/",
    "2524948": "https://www.yw.go.kr/tour/contents.do?key=885",
    "2609317": "http://www.jsimc.or.kr/layout/basic/page/page1/page05.html",
    "2610081": "https://www.durunubi.kr/4-2-1-1-walk-mobility-view-detail.do?crs_idx=T_CRS_MNG0000003454",
    "2615452": "https://tour.inje.go.kr/tour/around/around_look/around_look_nature?cid=254357&mode=read",
    "2661876": "https://www.chuncheon.go.kr/culture-leisure/leisure/leisure-bike/romantic-bicycle-path-guide/",
    "2674762": "https://www.high1.com/www/contents.do?key=1983",
    "2701989": "https://www.durunubi.kr/4-2-1-1-walk-mobility-view-detail.do?crs_idx=T_CRS_MNG0000001655",
    "2702108": "https://tour.pc.go.kr/Home/H20000/H20200/placeDetail?place_no=82",
    "2702189": "https://www.wolmyeong.com/",
    "2702231": "http://www.fishing12.co.kr",
    "2702243": "http://www.jangsaps.co.kr",
    "2702327": "https://www.heritage.go.kr/heri/cul/culSelectDetail.do?ccbaKdcd=15&ccbaAsno=00290000&ccbaCtcd=32",
    "2702441": "https://dragonfishing.sunsang24.com/",
    "2702507": "https://www.durunubi.kr/course-detail-view.do?crs_idx=T_CRS_MNG0000004213",
    "2702544": "http://tour.chuncheon.go.kr/contents.do?cid=11c74a6d47754a2cbb8a31329aca644f",
    "2702545": "https://www.chuncheon.go.kr/tour/destination/all-tour/detail/?tourId=203",
    "2702636": "https://www.chuncheon.go.kr/tour/destination/all-tour/detail/?tourId=233",
    "2705600": "https://www.wonju.go.kr/www/contents.do?key=6035",
    "2710731": "https://tour.pc.go.kr/Home/H20000/H20200/placeDetail?place_no=234",
    "2710789": "https://www.durunubi.kr/course-detail-view.do?crs_idx=T_CRS_MNG0000004211",
    "2710791": "https://tour.yangyang.go.kr/pub/funheparang.do",
    "2710807": "http://www.lepovalley.com/index",
    "2710813": "http://www.수산어촌체험마을.kr",
    "2710899": "https://www.instagram.com/cafe18hall/",
    "2714524": "https://www.sonohotelsresorts.com/calm_vp/entertainment/detail/ADD00078750",
    "2733036": "http://pom2018.org/",
    "2748089": "https://www.gwgs.go.kr/prog/tursmCn/tour/sub02_12/view.do?cntno=108",
    "2772349": "https://tour.pc.go.kr/Home/H30000/H30100/placeDetail?place_no=460",
    "2774498": "https://www.high1.com/waterworld/index.do",
    "2774550": "https://www.alpensia.com/ski/sled.do",
    "2774557": "https://www.alpensia.com/lc/cost-info.do",
    "2774559": "http://www.railpark.co.kr/",
    "2774565": "http://lugeworld.com/vivaldi-park/",
    "2774566": "http://www.ccmullegil.co.kr/",
    "2777982": "http://www.ariihills.co.kr",
    "2778061": "http://www.chiaktrail.kr/course/course.html?cid=1",
    "2782125": "http://www.sokchoboat.com/",
    "2784104": "http://www.daegwallyeongsupgil.kr/html/course/course2-2.html",
    "2791156": "http://www.komarine.kr/",
    "2791166": "http://www.sokchomarina.co.kr/default/",
    "2998006": "https://tour.pc.go.kr/Home/H40000/H40200/placeDetail?place_no=964",
    "3445878": "https://www.durunubi.kr/dmz-course-view.do?crsIdx=IDX00000000000000018",
    "3531540": "http://2018olympic.co.kr/",
}


def items(payload: dict) -> tuple[list[dict], int]:
    body = payload["response"]["body"]
    values = (body.get("items") or {}).get("item", [])
    if isinstance(values, dict):
        values = [values]
    return values or [], int(body.get("totalCount", len(values or [])))


def number(value) -> Decimal | None:
    try:
        return Decimal(str(value)) if value not in (None, "") else None
    except InvalidOperation:
        return None


def date(value) -> datetime | None:
    try:
        return datetime.strptime(str(value), "%Y%m%d") if value else None
    except ValueError:
        return None


def pick(row: dict, *names):
    return next((row[name] for name in names if row.get(name) not in (None, "")), None)


def homepage_url(value) -> str | None:
    text = unescape(str(value or "")).strip()
    match = re.search(r"https?://[^\s<>\"']+", text, flags=re.IGNORECASE)
    return match.group(0).rstrip(".,;)") if match else None


def stable_id(*values) -> str:
    raw = "|".join(str(value or "").strip() for value in values)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def normalized_place_name(value) -> str:
    text = str(value or "").lower()
    for corporate in ("주식회사", "유한회사", "(주)", "㈜"):
        text = text.replace(corporate, "")
    return re.sub(r"[^0-9a-z가-힣]", "", text)


def duplicate_area(row) -> str:
    if row.sigun:
        return normalized_place_name(row.sigun)
    match = re.search(r"([가-힣]+(?:시|군))", str(row.address or ""))
    return normalized_place_name(match.group(1)) if match else ""


def duplicate_activity_ids(rows: list, protected_ids: set[int] | None = None) -> set[int]:
    protected = protected_ids or set()
    groups: dict[tuple[str, str], list] = {}
    for row in rows:
        name, area = normalized_place_name(row.place_name), duplicate_area(row)
        if name and area:
            groups.setdefault((name, area), []).append(row)

    duplicates: set[int] = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        mission_rows = [row for row in group if row.id in protected]
        candidates = mission_rows or group
        survivor = min(
            candidates,
            key=lambda row: (
                SOURCE_PRIORITY.get(str(row.source or ""), 99),
                0 if row.representative_image_url else 1,
                0 if row.latitude is not None and row.longitude is not None else 1,
                row.id,
            ),
        )
        duplicates.update(
            row.id for row in group if row.id != survivor.id and row.id not in protected
        )
    return duplicates


def sigun(value) -> str | None:
    return next(
        (part for part in str(value or "").split() if part.endswith(("시", "군"))),
        None,
    )


def requested_gangwon_mountain(row: dict) -> bool:
    return (
        str(row.get("contentid")) in REQUESTED_MOUNTAIN_IDS
        and str(row.get("contenttypeid")) == "12"
        and row.get("cat3") == MOUNTAIN_CATEGORY_CODE
        and bool(row.get("title"))
        and str(row.get("addr1") or "").startswith(("강원특별자치도 ", "강원도 "))
    )


def tourism_sport(row: dict) -> str | None:
    if gangwon_mountain_place(row):
        return "hiking"
    if row.get("api_hiking_routes") and row.get("title") and row.get("addr1"):
        return "hiking"
    if str(row.get("contenttypeid") or "") != LEPORTS_CONTENT_TYPE:
        return None
    code = str(row.get("cat3") or "").upper()
    title = str(row.get("title") or "")
    if code in EXCLUDED_LEPORTS_CODES or any(
        keyword in title for keyword in EXCLUDED_LEPORTS_KEYWORDS
    ):
        return None
    if code in LEPORTS_CODE_SPORT:
        return LEPORTS_CODE_SPORT[code]
    text = " ".join(str(row.get(key) or "") for key in ("title", "cat1", "cat2", "cat3"))
    upper_text = text.upper()
    for keywords, sport in LEPORTS_KEYWORD_SPORT:
        if any(keyword.upper() in upper_text for keyword in keywords):
            return sport
    cat2 = str(row.get("cat2") or "").upper()
    if cat2 == "A0303":
        return "marine"
    if cat2 == "A0304":
        return "aerial"
    if cat2 == "A0305":
        return "multi_sports"
    return "athletics"


def olympic_sport_categories(row: dict) -> list[str]:
    title = re.sub(r"\s+", "", str(row.get("title") or ""))
    content_type = str(row.get("contenttypeid") or "")
    is_alpensia_sports = "알펜시아" in title and (
        content_type == LEPORTS_CONTENT_TYPE or "스키역사관" in title
    )
    is_legacy_museum = (
        "올림픽" in title and any(word in title for word in ("기념관", "뮤지엄"))
    ) or "스키역사관" in title

    if is_alpensia_sports:
        return ["snow", "olympic_legacy"]
    if is_legacy_museum:
        return ["olympic_legacy"]
    return []


def tourism_image(row: dict) -> str | None:
    value = row.get("firstimage") or row.get("firstimage2")
    if not value:
        return None
    return str(value).replace(
        "http://tong.visitkorea.or.kr/", "https://tong.visitkorea.or.kr/", 1
    )


def tourism_plain_text(value: str) -> str:
    return unescape(re.sub(r"<[^>]+>", " ", re.sub(
        r"<br\s*/?>", "\n", value, flags=re.I
    ))).strip()


def mountain_candidate(row: dict) -> bool:
    """Only actual Gangwon attractions, never businesses sharing a mountain name."""
    title = str(row.get("title") or "")
    return (
        str(row.get("contenttypeid")) == "12"
        and bool(title.strip())
        and str(row.get("addr1") or "").startswith(("강원특별자치도 ", "강원도 "))
        and not any(word in title for word in (*EXCLUDED_LEPORTS_KEYWORDS, "케이블카", "곤돌라"))
        and (str(row.get("cat3") or "").startswith("A0101")
             or any(word in title for word in ("등산", "산행", "탐방", "산", "봉", "령")))
    )


def gangwon_mountain_place(row: dict) -> bool:
    if not mountain_candidate(row):
        return False
    code, title = str(row.get("cat3") or ""), str(row.get("title") or "")
    if code == MOUNTAIN_CATEGORY_CODE:
        return True
    if code in {"A01010100", "A01010200", "A01010300"} and "산" in title:
        return True
    if row.get("api_hiking_routes"):
        return True
    # Other natural attractions need explicit activity evidence in source text.
    text = tourism_plain_text(str(row.get("overview") or ""))
    explicit_hiking = re.search(r"등산로|등산\s*코스|산행\s*코스|산악\s*탐방", text)
    mountain_trail = re.search(r"(?:산|봉|령)(?:\s|$|\()", title) and re.search(r"탐방로|탐방\s*코스", text)
    return code.startswith("A0101") and bool(explicit_hiking or mountain_trail)


def tourism_item(row: dict, category: str = "tour") -> dict:
    sport_name = tourism_sport(row) if category == "tour" else None
    sport_categories = olympic_sport_categories(row) if category == "tour" else []
    content_id = str(row["contentid"])
    source_url = OFFICIAL_SPORT_URLS.get(content_id) or homepage_url(row.get("homepage"))
    image_url = tourism_image(row)
    starts_at = date(row.get("eventstartdate"))
    ends_at = date(row.get("eventenddate"))
    if sport_categories and not sport_name:
        sport_name = "olympic_legacy"
    source_metadata = {
        key: value
        for key, value in row.items()
        if key in {"contenttypeid", "cat1", "cat2", "cat3", "tel", "zipcode"}
    }
    if category == "event":
        if end_day := ends_at or starts_at:
            ends_at = datetime.combine(end_day.date(), time(23, 59, 59))
        if not source_url and content_id.isascii() and content_id.isdigit():
            source_url = f"https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId={content_id}"
        # Keep the publisher's original for photos that prohibit changes.
        image_url = tourism_image({"firstimage": row.get("firstimage")})
        license_type = {"Type1": 1, "Type3": 3}.get(row.get("cpyrhtDivCd"))
        if license_type and image_url and image_url.startswith("https://tong.visitkorea.or.kr/cms/"):
            source_metadata |= {
                "imageType": "photo",
                "imageAttribution": {
                    "credit": "한국관광공사 TourAPI",
                    "sourceUrl": image_url,
                    "license": f"공공누리 제{license_type}유형",
                    "licenseUrl": f"https://www.kogl.or.kr/info/licenseType{license_type}.do",
                    "reference": True,
                },
            }
        else:
            image_url = None
    if sport_categories:
        source_metadata["sport_categories"] = sport_categories
    if row.get("api_hiking_routes"):
        source_metadata["hiking_routes"] = row["api_hiking_routes"]
        source_metadata["hiking_source"] = f"{KOR_BASE}/detailInfo2"
        source_metadata["facility_type"] = "등산로 안내가 있는 산·국립공원"
    if row.get("hiking_lookup_failed"):
        source_metadata["hiking_lookup_failed"] = True
    if sport_name == "hiking" and gangwon_mountain_place(row):
        source_metadata.setdefault("facility_type", "산·산행 탐방지")
        source_metadata["hiking_classification"] = "tourapi_category_or_guidance"
    return {
        "external_id": content_id,
        "category": "sports" if sport_name else category,
        "place_name": row.get("title") or "",
        "representative_image_url": image_url,
        "sport_name": sport_name,
        "region": "강원특별자치도",
        "sigun": sigun(row.get("addr1")),
        "latitude": number(row.get("mapy")),
        "longitude": number(row.get("mapx")),
        "summary": "\n\n".join(
            f"{detail['infoname']}\n{tourism_plain_text(detail['infotext'])}"
            for detail in row.get("api_hiking_routes", [])
        ) or (tourism_plain_text(str(row.get("overview") or ""))
              if sport_name == "hiking" else None) or None,
        "address": " ".join(filter(None, (row.get("addr1"), row.get("addr2")))) or None,
        "source_url": source_url,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "source_metadata": source_metadata,
        "upstream_visible": str(row.get("showflag", "1")) != "0",
    }


def durunubi_item(row: dict) -> dict:
    external_id = pick(row, "crsIdx", "routeIdx", "route_idx", "crs_idx")
    return {
        "external_id": str(external_id) if external_id is not None else "",
        "category": "sports",
        "place_name": pick(row, "crsKorNm", "routeNm", "crsNm") or "",
        "representative_image_url": pick(row, "crsImg", "imageUrl", "imgUrl"),
        "sport_name": "trekking",
        "region": "강원특별자치도",
        "sigun": sigun(pick(row, "sigun", "address", "addr")),
        "latitude": number(pick(row, "crsLat", "mapy", "lat")),
        "longitude": number(pick(row, "crsLon", "mapx", "lon", "lng")),
        "summary": pick(row, "crsContents", "crsSummary", "routeInfo"),
        "address": pick(row, "sigun", "address", "addr"),
        "source_url": pick(row, "gpxPath", "gpxUrl"),
        "starts_at": None,
        "ends_at": None,
        "source_metadata": {
            "difficulty": pick(row, "crsLevel", "routeLevel"),
            "distance": pick(row, "crsDstnc", "routeLength"),
            "duration": pick(row, "crsTotlRqrmHour", "requiredTime"),
        },
    }


def ski_golf_item(row: dict) -> dict:
    kind = str(row.get("업태구분명") or "")
    name = str(row.get("업소명") or "").strip()
    address = str(row.get("주소") or "").strip()
    sport_name = "ski" if "스키" in kind else "golf"
    source_metadata = {"business_status": row.get("영업상태"), "type": kind}
    if "스키" in kind and "용평스키장" in re.sub(r"\s+", "", name):
        source_metadata["sport_categories"] = ["snow", "olympic_legacy"]
    return {
        "external_id": stable_id(name, address, kind),
        "category": "sports",
        "place_name": name,
        "representative_image_url": None,
        "sport_name": sport_name,
        "region": "강원특별자치도",
        "sigun": sigun(address),
        "latitude": None,
        "longitude": None,
        "summary": f"강원특별자치도 등록 {kind}",
        "address": address or None,
        "source_url": "https://www.data.go.kr/data/3045451/fileData.do",
        "starts_at": None,
        "ends_at": None,
        "source_metadata": source_metadata,
    }


def marine_item(row: dict) -> dict:
    name = str(row.get("상호") or "").strip()
    address = str(row.get("주소") or "").strip()
    return {
        "external_id": stable_id(name, address),
        "category": "sports",
        "place_name": name,
        "representative_image_url": None,
        "sport_name": "marine",
        "region": "강원특별자치도",
        "sigun": str(row.get("시군") or "").strip() or sigun(address),
        "latitude": None,
        "longitude": None,
        "summary": "강원 동해안 해양·수상레저 체험 업체",
        "address": address or None,
        "source_url": "https://www.data.go.kr/data/3045471/fileData.do",
        "starts_at": None,
        "ends_at": None,
        "source_metadata": None,
    }


def marine_facility_item(row: dict) -> dict:
    name = str(row.get("시설 명") or "").strip()
    address = str(row.get("주소") or row.get("지번 주소") or "").strip()
    return {
        "external_id": stable_id(row.get("시설 코드"), name, address),
        "category": "sports",
        "place_name": name,
        "representative_image_url": None,
        "sport_name": "marine",
        "region": str(row.get("시도") or "강원특별자치도").strip(),
        "sigun": str(row.get("시군구") or "").strip() or sigun(address),
        "latitude": number(row.get("위도")),
        "longitude": number(row.get("경도")),
        "summary": "강원 동해안 해양레저 관광시설",
        "address": address or None,
        "source_url": "https://www.data.go.kr/data/15111483/fileData.do",
        "starts_at": None,
        "ends_at": None,
        "source_metadata": {"business_type": row.get("업종"), "town": row.get("읍면동")},
    }


def oxygen_road_item(row: dict) -> dict:
    name = str(row.get("길명칭") or "").strip()
    guide = str(row.get("길도우미") or "").strip()
    return {
        "external_id": stable_id(row.get("시군명"), name),
        "category": "sports",
        "place_name": name,
        "representative_image_url": None,
        "sport_name": "trekking",
        "region": str(row.get("시도명") or "강원특별자치도").strip(),
        "sigun": str(row.get("시군명") or "").strip() or None,
        "latitude": None,
        "longitude": None,
        "summary": str(row.get("코스정보") or "강원 산소길 트레킹 코스").strip(),
        "address": guide or None,
        "source_url": "https://www.data.go.kr/data/3045500/fileData.do",
        "starts_at": None,
        "ends_at": None,
        "source_metadata": {
            "contact": row.get("문의전화"),
            "distance": row.get("걷는거리"),
            "duration": row.get("걷는시간"),
            "nearby": row.get("주변 볼거리"),
        },
    }


def in_gangwon(row: dict) -> bool:
    statuses = [
        gangwon_address_status(str(row[key]))
        for key in ("address", "addr", "addr1", "sigun", "시군구", "주소")
        if row.get(key)
    ]
    if False in statuses:
        return False
    if True in statuses:
        return True
    latitude = number(pick(row, "crsLat", "mapy", "lat", "latitude", "mntnLat", "mtnLat"))
    longitude = number(
        pick(row, "crsLon", "mapx", "lon", "lng", "longitude", "mntnLot", "mtnLon")
    )
    return bool(latitude and longitude and Decimal("37") <= latitude <= Decimal("38.7") and Decimal("127") <= longitude <= Decimal("129.5"))


class TourismSync:
    def __init__(self, client: httpx.AsyncClient, repository: ActivityRepository, key: str):
        self.client, self.repository, self.key = client, repository, unquote(key.strip())

    async def _get(self, url: str, params: dict) -> dict:
        if not self.key:
            raise RuntimeError("DATA_GO_KR_SERVICE_KEY is required")
        for attempt in range(3):
            try:
                response = await self.client.get(url, params={"serviceKey": self.key} | params)
                if response.status_code == 429 or response.status_code >= 500:
                    raise httpx.HTTPStatusError("retryable", request=response.request, response=response)
                response.raise_for_status()
                payload = response.json()
                header = payload.get("response", {}).get("header", {})
                if header.get("resultCode") not in (None, "0000", "00"):
                    raise ValueError(f"TourAPI resultCode={header['resultCode']}")
                return payload
            except (httpx.HTTPError, ValueError):
                if attempt == 2:
                    raise
                await asyncio.sleep(2**attempt)
        raise RuntimeError

    async def _pages(self, url: str, params: dict) -> list[dict]:
        page, result = 1, []
        while True:
            payload = await self._get(url, params | {"pageNo": page, "numOfRows": 100})
            if "totalCount" not in payload["response"]["body"]:
                raise ValueError(f"Missing totalCount on page {page} from {url}")
            batch, total = items(payload)
            if not batch and total > len(result):
                raise ValueError(f"Incomplete page {page} from {url}")
            result.extend(batch)
            if not batch or len(result) >= total:
                return result
            page += 1

    async def _file_rows(self, page_url: str) -> list[dict]:
        dataset, operation, columns = GANGWON_FILE_DATASETS[page_url]
        snapshot_dir = os.getenv("TOURISM_CSV_DIR")
        if snapshot_dir:
            content = (Path(snapshot_dir) / f"{dataset}.csv").read_bytes()
            try:
                text = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = content.decode("cp949")
            reader = csv.DictReader(io.StringIO(text), strict=True)
            if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError(f"Invalid file-data CSV header for {dataset}")
            rows = list(reader)
            if any(None in row or None in row.values() for row in rows):
                raise ValueError(f"Incomplete file-data CSV row for {dataset}")
        else:
            rows = await self._file_api_rows(f"{ODCLOUD_API}/{dataset}/v1/{operation}")

        if any(not columns <= row.keys() for row in rows):
            raise ValueError(f"Unexpected file-data columns for {dataset}")
        return rows

    async def _file_api_rows(self, url: str) -> list[dict]:
        page, total, rows = 1, None, []
        while True:
            payload = await self._get(url, {"page": page, "perPage": 100, "returnType": "JSON"})
            batch = payload.get("data")
            page_total = payload.get("totalCount")
            if (
                type(page_total) is not int or page_total < 0
                or payload.get("page") != page or payload.get("matchCount") != page_total
                or (total is not None and total != page_total)
                or not isinstance(batch, list)
                or payload.get("currentCount") != len(batch)
                or any(not isinstance(row, dict) for row in batch)
                or len(rows) + len(batch) > page_total
                or (not batch and len(rows) < page_total)
            ):
                raise ValueError(f"Incomplete file-data API snapshot on page {page}")
            rows.extend(batch)
            if len(rows) == page_total:
                return rows
            total = page_total
            page += 1

    async def _fill_homepages(self, rows: list[dict], common: dict) -> list[dict]:
        semaphore = asyncio.Semaphore(8)

        async def fill(row: dict) -> None:
            content_id = str(row.get("contentid") or "")
            if not content_id or content_id in OFFICIAL_SPORT_URLS:
                return
            if tourism_item(row)["category"] != "sports" and not mountain_candidate(row):
                return
            try:
                async with semaphore:
                    payload = await self._get(
                        f"{KOR_BASE}/detailCommon2",
                        common
                        | {
                            "contentId": content_id,
                            "defaultYN": "N",
                            "firstImageYN": "N",
                            "areacodeYN": "N",
                            "catcodeYN": "N",
                            "addrinfoYN": "N",
                            "mapinfoYN": "N",
                            "overviewYN": "Y" if mountain_candidate(row) else "N",
                        },
                    )
                details, _ = items(payload)
                if details and homepage_url(details[0].get("homepage")):
                    row["homepage"] = details[0]["homepage"]
                if details and mountain_candidate(row):
                    row["overview"] = details[0].get("overview")
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                return

        await asyncio.gather(*(fill(row) for row in rows))
        return rows

    async def _fill_hiking_routes(self, rows: list[dict], common: dict) -> None:
        """Promote only named API places with explicit upstream hiking guidance."""
        semaphore = asyncio.Semaphore(1)

        async def fill(row: dict) -> None:
            if (str(row.get("contenttypeid")) != "12"
                    or (not mountain_candidate(row) and row.get("cat3") != MOUNTAIN_CATEGORY_CODE
                        and "산" not in str(row.get("title") or ""))
                    or not row.get("addr1") or not row.get("contentid")):
                return
            try:
                async with semaphore:
                    payload = await self._get(f"{KOR_BASE}/detailInfo2", common | {
                        "contentId": str(row["contentid"]), "contentTypeId": "12",
                        "numOfRows": 100, "pageNo": 1,
                    })
                    await asyncio.sleep(0.2)
                details, _ = items(payload)
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                row["hiking_lookup_failed"] = True
                return
            routes = [
                {"infoname": str(detail["infoname"]), "infotext": str(detail["infotext"])}
                for detail in details
                if ("등산로" in str(detail.get("infoname") or "")
                    or (mountain_candidate(row) and any(label in str(detail.get("infoname") or "")
                        for label in ("등산코스", "산행코스", "탐방로", "탐방코스"))))
                and tourism_plain_text(str(detail.get("infotext") or ""))
                not in {"", "없음", "-", "해당없음"}
            ]
            if routes:
                row["api_hiking_routes"] = routes

        await asyncio.gather(*(fill(row) for row in rows))

    async def _fill_locations(self, rows: list[dict]) -> list[dict]:
        kakao_key = os.getenv("KAKAO_CLIENT_ID")
        if not kakao_key:
            return rows
        headers = {"Authorization": f"KakaoAK {kakao_key}"}
        for row in rows:
            address = (display_address(row.get("address")) or "").strip()
            has_coordinates = row.get("latitude") is not None and row.get("longitude") is not None
            if bool(address) == has_coordinates:
                continue
            try:
                if address:
                    response = await self.client.get(
                        KAKAO_ADDRESS_URL, params={"query": address}, headers=headers
                    )
                    response.raise_for_status()
                    document = response.json().get("documents", [])[0]
                    latitude, longitude = number(document.get("y")), number(document.get("x"))
                    if latitude is not None and longitude is not None:
                        row["latitude"], row["longitude"] = latitude, longitude
                elif has_coordinates:
                    response = await self.client.get(
                        KAKAO_COORD_TO_ADDRESS_URL,
                        params={"x": row["longitude"], "y": row["latitude"]},
                        headers=headers,
                    )
                    response.raise_for_status()
                    document = response.json().get("documents", [])[0]
                    location = document.get("road_address") or document.get("address") or {}
                    if location.get("address_name"):
                        row["address"] = location["address_name"]
            except (httpx.HTTPError, AttributeError, IndexError, TypeError, ValueError):
                continue
        return rows

    async def _load_places(self, common: dict, area_code: str) -> list[dict]:
        places = await self._pages(
            f"{KOR_BASE}/areaBasedSyncList2", common | {"areaCode": area_code}
        )
        return [
            row
            for row in places
            if str(row.get("contentid")) not in EXCLUDED_TOURISM_CONTENT_IDS
        ]

    async def _festival_rows(self, common: dict, flags: dict[str, str]) -> list[dict]:
        today = datetime.now(SEOUL).strftime("%Y%m%d")
        festivals = await self._pages(
            f"{KOR_BASE}/searchFestival2",
            common | {"lDongRegnCd": GANGWON_LEGAL_REGION_CODE, "eventStartDate": today},
        )
        rows = []
        for row in festivals:
            content_id = str(row.get("contentid") or "")
            if not content_id or str(row.get("lDongRegnCd")) != GANGWON_LEGAL_REGION_CODE:
                continue
            values = tourism_item(row | {"showflag": flags.get(content_id, "1")}, "event")
            if content_id not in flags:
                values.pop("upstream_visible")
            rows.append(values)
        return rows

    async def _tourapi_day(self, day: calendar_date, *, full: bool) -> int:
        common = {"MobileOS": "ETC", "MobileApp": "Snupel", "_type": "json"}
        codes = await self._pages(f"{KOR_BASE}/areaCode2", common)
        area_code = next(str(row["code"]) for row in codes if "강원" in row.get("name", ""))
        if full:
            changed = await self._load_places(common, area_code)
        else:
            changed = await self._pages(
                f"{KOR_BASE}/areaBasedSyncList2",
                common | {"modifiedtime": day.strftime("%Y%m%d")},
            )
        ids = [str(row["contentid"]) for row in changed if row.get("contentid")]
        if (full and not changed) or len(ids) != len(set(ids)):
            raise ValueError("empty or duplicate tourism sync list")
        flags = {str(row["contentid"]): str(row.get("showflag", "1"))
                 for row in changed if row.get("contentid")}
        hidden = {content_id for content_id, flag in flags.items() if flag == "0"}
        places = [row for row in changed
                  if row.get("contentid") and str(row.get("contenttypeid")) != "15"
                  and str(row.get("contentid")) not in EXCLUDED_TOURISM_CONTENT_IDS
                  and str(row.get("showflag", "1")) != "0"
                  and (str(row.get("areacode")) == area_code
                       or str(row.get("addr1") or "").startswith("강원"))]
        if full and not places:
            raise ValueError("No visible Gangwon places in tourism snapshot")
        if not full:
            hidden |= {str(row["contentid"]) for row in changed
                       if row.get("contentid") and str(row.get("areacode")) != area_code
                       and not str(row.get("addr1") or "").startswith("강원")}
        festivals = []
        if full or day == datetime.now(SEOUL).date() - timedelta(days=1):
            festivals = await self._festival_rows(common, flags)
        await self._fill_hiking_routes(places, common)
        await self._fill_homepages(places, common)
        rows = [tourism_item(row) for row in places] + festivals
        await self._fill_locations(rows)
        if full:
            count = await self.repository.sync_source(
                "tourapi", rows, datetime.now(SEOUL).replace(tzinfo=None)
            )
        else:
            count = await self.repository.sync_changes(
                "tourapi", rows, datetime.now(SEOUL).replace(tzinfo=None)
            )
        await self.repository.hide_upstream_ids("tourapi", hidden)
        return count

    async def run(self) -> dict[str, int]:
        target = datetime.now(SEOUL).date() - timedelta(days=1)
        result: dict[str, int] = {}
        self.errors: list[str] = []
        state = await self.repository.sync_state("tourapi")
        start = state.last_success_date + timedelta(days=1) if state and state.last_success_date else target
        for day in (start + timedelta(days=index) for index in range(max(0, (target - start).days + 1))):
            try:
                async with self.repository.session.begin_nested():
                    count = await self._tourapi_day(day, full=state is None or state.last_success_date is None)
                    await self.repository.record_sync("tourapi", day=day, count=count)
                await self.repository.session.commit()
                result["tourapi"] = result.get("tourapi", 0) + count
            except Exception as exc:
                self.errors.append("tourapi")
                result["tourapi_unavailable"] = 1
                await self.repository.record_sync_error("tourapi", type(exc).__name__)
                await self.repository.session.commit()
                break

        common = {"MobileOS": "ETC", "MobileApp": "Snupel", "_type": "json"}
        sources = (
            ("durunubi", lambda: self._pages(DURUNUBI_URL, common), durunubi_item, True),
            ("gangwon_ski_golf", lambda: self._file_rows(SKI_GOLF_DATA_URL), ski_golf_item, False),
            ("gangwon_marine", lambda: self._file_rows(MARINE_DATA_URL), marine_item, False),
            ("gangwon_marine_facility", lambda: self._file_rows(MARINE_FACILITY_DATA_URL), marine_facility_item, False),
            ("gangwon_oxygen_road", lambda: self._file_rows(OXYGEN_ROAD_DATA_URL), oxygen_road_item, False),
        )
        for source, fetch, convert, gangwon_only in sources:
            try:
                raw = await fetch()
                if source == "gangwon_marine":
                    raw = list({tuple(sorted(row.items())): row for row in raw}.values())
                if source == "gangwon_marine_facility":
                    raw = [row for row in raw if "해양레저" in str(row.get("업종") or "")]
                if gangwon_only:
                    raw = [row for row in raw if in_gangwon(row)]
                rows = [convert(row) for row in raw]
                if not rows or any(not row["external_id"] or not row["place_name"] for row in rows):
                    raise ValueError("empty or unidentified source snapshot")
                if len({row["external_id"] for row in rows}) != len(rows):
                    raise ValueError("duplicate source IDs in snapshot")
                previous = await self.repository.sync_state(source)
                if previous and previous.item_count and len(rows) * 2 < previous.item_count:
                    raise ValueError("source snapshot shrank by more than half")
                await self._fill_locations(rows)
                async with self.repository.session.begin_nested():
                    result[source] = await self.repository.sync_source(
                        source, rows, datetime.now(SEOUL).replace(tzinfo=None)
                    )
                    await self.repository.record_sync(source, day=None, count=result[source])
                await self.repository.session.commit()
            except Exception as exc:
                self.errors.append(source)
                result[f"{source}_unavailable"] = 1
                await self.repository.record_sync_error(source, type(exc).__name__)
                await self.repository.session.commit()
        try:
            async with self.repository.session.begin_nested():
                result["mountain100"] = await self.repository.sync_source(
                    "mountain100", [], datetime.now(SEOUL).replace(tzinfo=None)
                )
                await self.repository.record_sync("mountain100", day=None, count=0)
            await self.repository.session.commit()
        except Exception as exc:
            result["mountain100_unavailable"] = 1
            await self.repository.record_sync_error("mountain100", type(exc).__name__)
            await self.repository.session.commit()
        try:
            async with self.repository.session.begin_nested():
                candidates, protected_ids = await self.repository.sports_dedup_candidates()
                duplicate_ids = duplicate_activity_ids(candidates, protected_ids)
                result["duplicates_deactivated"] = await self.repository.deactivate_activity_ids(duplicate_ids)
                await self.repository.record_sync("duplicates", day=None, count=len(duplicate_ids))
            await self.repository.session.commit()
        except Exception as exc:
            result["duplicates_unavailable"] = 1
            await self.repository.record_sync_error("duplicates", type(exc).__name__)
            await self.repository.session.commit()
        return result


async def sync_tourism(*, run_now: bool = False) -> dict[str, int]:
    if not run_now and datetime.now(SEOUL).time() < time(8, 30):
        return {"deferred_until_0830": 1}
    key = os.getenv("DATA_GO_KR_SERVICE_KEY")
    async with SessionLocal() as session, httpx.AsyncClient(timeout=20) as client:
        result = await TourismSync(client, ActivityRepository(session), key or "").run()
    failed = [source.removesuffix("_unavailable") for source in result if source.endswith("_unavailable")]
    if failed and all(os.getenv(name) for name in ("MAIL_USERNAME", "MAIL_PASSWORD", "MAIL_FROM")):
        for email in admins():
            try:
                await asyncio.to_thread(
                    send_mail, email, "강원 스포츠 패스포트 관광 데이터 동기화 실패",
                    "실패한 소스: " + ", ".join(failed) + "\n서버 동기화 로그와 sync_state를 확인해 주세요.",
                )
            except Exception as exc:
                print(f"Sync alert delivery failed: {type(exc).__name__}", file=sys.stderr)
    return result


async def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronize tourism data.")
    parser.add_argument("--now", action="store_true", help="Run immediately, regardless of the 08:30 Asia/Seoul schedule.")
    args = parser.parse_args()
    counts = await sync_tourism(run_now=args.now)
    print(" ".join(f"{source}={count}" for source, count in counts.items()))
    if any(source.endswith("_unavailable") for source in counts):
        print("Tourism sync failed for one or more sources", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
