"""Attach licensed photography and the official poster to the winter events."""

from datetime import datetime, timedelta

from alembic import op
import sqlalchemy as sa


revision = "0055_winter_event_photos"
down_revision = "0054_winter_events"
branch_labels = None
depends_on = None

BASE_URL = "https://objectstorage.ap-tokyo-1.oraclecloud.com/n/nr9yhdas9piz/b/snupel-event-photos/o/winter-2026"


def _photo(source, identifier, date, filename, caption, credit, original, license, terms, *,
           kind="photo", reference=True):
    return source, identifier, datetime.fromisoformat(date), filename, {
        "imageType": kind,
        "imageCaption": caption,
        "imageEventDate": date,
        "imageAttribution": {
            "credit": credit,
            "sourceUrl": original,
            "license": license,
            "licenseUrl": terms,
            "reference": reference,
        },
    }


PHOTOS = (
    _photo(
        "tourapi", "4185155", "2026-12-01",
        "gangneung-central-market-af44b0b6a647.jpg",
        "강릉 중앙·성남 전통시장 전경",
        "Mobius6 · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:Jungang_Seongnam_Traditional_Market_20220430_001.jpg",
        "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/",
    ),
    _photo(
        "official_gangwon", "official-2026-gangneung-ice-hockey", "2026-12-03",
        "gangneung-hockey-centre-bf55f4a7199a.jpg",
        "강릉하키센터 전경 (2018년)",
        "Christophe95 · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:Gangneung_Hockey_Centre_in_2018.jpg",
        "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/",
    ),
    _photo(
        "official_gangwon", "official-2026-inje-sunshine-tree", "2026-12-11",
        "korean-fir-christmas-trees-6aa791acccf4.jpg",
        "국립백두대간수목원의 크리스마스트리 전시",
        "한국수목원정원관리원 김정인 (2021)",
        "https://www.kogl.or.kr/recommend/recommendDivView.do?division=img&recommendIdx=58996",
        "공공누리 제1유형", "https://www.kogl.or.kr/info/licenseType1.do",
    ),
    _photo(
        "official_gangwon", "official-2026-pyeongchang-snowrun", "2026-12-12",
        "alpensia-ski-jump-c10290549bf7.jpg",
        "평창 알펜시아 스키점프센터 전경",
        "Sharon Hahn Darlin · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:Alpensia_Stadium_and_Ski_Jumping_Center,_Pyeongchang-gun,_Gangwon-do,_South_Korea.jpg",
        "CC BY 2.0", "https://creativecommons.org/licenses/by/2.0/",
    ),
    _photo(
        "official_gangwon", "official-2026-pyeongchang-cross-country-fec", "2026-12-16",
        "alpensia-cross-country-3b59b07fccd3.png",
        "2018 평창 동계올림픽 여자 크로스컨트리 계주 당시 알펜시아 경기장",
        "U.S. Mission Korea · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:Women%27s_Cross_Country_5KM_Relay_CubeMap_360_(03).png",
        "미국 정부 저작물 · 퍼블릭 도메인", "https://creativecommons.org/publicdomain/mark/1.0/",
    ),
    _photo(
        "tourapi", "4181749", "2026-12-18",
        "hoengseong-christmas-poster-1a31f7076c0a.jpg",
        "2026 횡성 트윙클 크리스마스가든 축제 공식 포스터",
        "한국관광공사 TourAPI",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=4181749",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
        kind="poster", reference=False,
    ),
    _photo(
        "official_gangwon", "official-2026-wonju-mirinae-night", "2026-12-22",
        "wonju-bangok-station-e26cdb6b857c.jpg",
        "원주 반곡동 일대의 반곡역",
        "한국관광공사 TourAPI",
        "https://tong.visitkorea.or.kr/cms/resource/71/3083271_image2_1.JPG",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
    ),
    _photo(
        "official_gangwon", "official-2026-gangneung-christmas", "2026-12-23",
        "gangneung-wolhwa-street-952a0042961f.jpg",
        "강릉크리스마스겨울축제 개최 장소인 월화거리",
        "한국관광공사 TourAPI",
        "https://tong.visitkorea.or.kr/cms/resource/04/4136304_image2_1.jpg",
        "공공누리 제1유형", "https://www.kogl.or.kr/info/licenseType1.do",
    ),
    _photo(
        "tourapi", "674023", "2026-12-31",
        "gangneung-sunrise-fireworks-35f43e77e95e.jpg",
        "강릉 해맞이 행사 자료 사진",
        "한국관광공사 TourAPI",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=674023",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
    ),
    _photo(
        "tourapi", "386053", "2027-01-01",
        "pyeongchang-trout-festival-caa6de5a2741.jpg",
        "2026년 평창송어축제",
        "한국관광공사 TourAPI",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=386053",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
    ),
    _photo(
        "official_gangwon", "official-2027-hongcheon-ice", "2027-01-08",
        "hongcheon-ice-festival-31ebd5d187a5.jpg",
        "2025년 홍천강 꽁꽁축제",
        "한국관광공사 TourAPI",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=1769697",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
    ),
    _photo(
        "tourapi", "507599", "2027-01-09",
        "hwacheon-sancheoneo-cf47fb62eca1.jpg",
        "2026년 화천 산천어축제",
        "한국관광공사 TourAPI",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=507599",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
    ),
    _photo(
        "tourapi", "1882134", "2027-01-16",
        "cheorwon-ice-trekking-a15a6ab9a485.jpg",
        "2026년 철원 한탄강 얼음트레킹 축제",
        "한국관광공사 TourAPI",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=1882134",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
    ),
    _photo(
        "official_gangwon", "official-2027-pyeongchang-cross-country-fec", "2027-01-23",
        "olympic-cross-country-skier-22095232a1e3.jpg",
        "2018 평창 동계올림픽 당시 크로스컨트리 스키 경기",
        "Justhamade · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:Ke_Quyen_Lam_-_Olympic_Skate_Skier.jpg",
        "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/",
    ),
    _photo(
        "official_gangwon", "official-2027-pyeongchang-alpine-fec", "2027-01-25",
        "yongpyeong-ski-resort-877971e8fa23.jpg",
        "평창 모나 용평리조트 스키장 전경",
        "Dittwjfsdgkvkdjg · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:YongpyeongSki.jpg",
        "CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/",
    ),
    _photo(
        "official_gangwon", "official-2027-daegwallyeong-snow", "2027-01-29",
        "daegwallyeong-snow-festival-506f4d52aef7.jpg",
        "2026년 대관령눈꽃축제",
        "한국관광공사 TourAPI",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=391883",
        "공공누리 제3유형", "https://www.kogl.or.kr/info/licenseType3.do",
    ),
    _photo(
        "official_gangwon", "official-2027-daegwallyeong-winter-trail", "2027-01-30",
        "seonjaryeong-snow-trail-c58f94bee8d7.jpg",
        "눈 덮인 선자령 능선 (2015년)",
        "한국문화관광연구원",
        "https://www.kogl.or.kr/recommend/recommendDivView.do?division=img&recommendIdx=2474",
        "공공누리 제1유형", "https://www.kogl.or.kr/info/licenseType1.do",
    ),
    _photo(
        "official_gangwon", "official-2027-national-para-winter-sports", "2027-02-02",
        "gangneung-para-curling-2e418201b28b.jpg",
        "2018 평창 동계패럴림픽 당시 강릉컬링센터의 대한민국 선수단",
        "Trainholic · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:2018_Paralympics_Gangneung_Curling_Centre_Team_Korea.jpg",
        "CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0/",
    ),
    _photo(
        "official_gangwon", "official-2027-national-winter-sports", "2027-02-17",
        "pyeongchang-winter-sports-1ce91f4a6f08.jpg",
        "2018 평창 동계올림픽 크로스컨트리 경기의 크리스타 패르매코스키",
        "Palsternakka · Wikimedia Commons",
        "https://commons.wikimedia.org/wiki/File:Krista_P%C3%A4rm%C3%A4koski_(40486118121).jpg",
        "CC BY 2.0", "https://creativecommons.org/licenses/by/2.0/",
    ),
)


def upgrade() -> None:
    connection = op.get_bind()
    activities = sa.table(
        "activities",
        sa.column("category", sa.String()),
        sa.column("source", sa.String()),
        sa.column("external_id", sa.String()),
        sa.column("starts_at", sa.DateTime()),
        sa.column("metadata", sa.JSON()),
        sa.column("representative_image_url", sa.Text()),
    )
    for source, identifier, day, filename, photo in PHOTOS:
        edition = (
            activities.c.category == "event",
            activities.c.source == source,
            activities.c.external_id == identifier,
            activities.c.starts_at >= day,
            activities.c.starts_at < day + timedelta(days=1),
        )
        row = connection.execute(sa.select(activities.c.metadata).where(*edition)).one_or_none()
        if row is None:
            continue
        previous = row.metadata if isinstance(row.metadata, dict) else {}
        connection.execute(activities.update().where(*edition).values(
            representative_image_url=f"{BASE_URL}/{filename}", metadata=previous | photo,
        ))


def downgrade() -> None:
    # Keep published images available from existing event links.
    pass
