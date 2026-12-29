"""Add landscape card images from organizer pages and documented venues."""

from datetime import date, timedelta

from alembic import op
import sqlalchemy as sa


revision = "0057_official_event_covers"
down_revision = "0056_sports_event_refresh"
branch_labels = None
depends_on = None


def _cover(source, external_id, day, url, source_url, credit, caption, *, kind="photo", **license_info):
    return source, external_id, date.fromisoformat(day), {
        "url": url, "sourceUrl": source_url, "credit": credit, "caption": caption,
        "kind": kind, **license_info,
    }


COVERS = (
    _cover(
        "official_gangwon", "official-2027-para-nordic-ski", "2027-01-08",
        "https://thumb.wikimedia.org/wikipedia/commons/thumb/7/76/"
        "2018_Paralympics_Alpensia_Biathlon_Centre.jpg/960px-2018_Paralympics_Alpensia_Biathlon_Centre.jpg",
        "https://commons.wikimedia.org/wiki/File:2018_Paralympics_Alpensia_Biathlon_Centre.jpg",
        "Trainholic · Wikimedia Commons", "2018 평창 동계패럴림픽 알펜시아 바이애슬론센터",
        license="CC BY-SA 3.0", licenseUrl="https://creativecommons.org/licenses/by-sa/3.0/",
    ),
    _cover(
        "tourapi", "1882134", "2027-01-16",
        "https://www.kogl.or.kr/upload_recommend/thumb_V/"
        "%EC%A7%80%EC%97%AD%EB%B3%84%EA%B4%80%EA%B4%91%EC%A7%80/"
        "%EA%B0%95%EC%9B%90%EB%8F%84/%EC%B2%A0%EC%9B%90/thumb_%EA%B3%A0%EC%84%9D%EC%A0%95_05.jpg",
        "https://www.kogl.or.kr/recommend/recommendDivView.do?division=img&oc=&recommendIdx=2453",
        "한국문화관광연구원", "철원 한탄강 고석정 일대 참고 사진 (2015년)",
        license="공공누리 제1유형", licenseUrl="https://www.kogl.or.kr/info/licenseType1.do",
    ),
    _cover(
        "official_gangwon", "official-2027-taebaek-snow-trail", "2027-01-24",
        "https://cdn.imweb.me/thumbnail/20261118/15df4bba44adb.png",
        "https://snowtrail.kr/", "스노우 트레일 런 태백 공식 홈페이지", "태백 스노우 트레일 런 공식 메인 이미지",
        kind="poster",
    ),
    _cover(
        "official_gangwon", "official-2027-daegwallyeong-winter-trail", "2027-01-30",
        "https://daegwallyeongrun.com/images/covers/go-winter.jpg",
        "https://daegwallyeongrun.com/ko/races/go-winter",
        "대관령 시리즈 공식 홈페이지", "대관령 겨울 트레일런·트레킹 공식 대표 이미지",
    ),
    _cover(
        "official_gangwon", "official-2027-daegwallyeong-winter-marathon", "2027-01-31",
        "https://cdn.mara1080.com/IMAGE/EVENT/02c9fe8b-42c0-4468-830d-69c82866f1e8_"
        "270131_%EC%95%8C%EB%AA%B8%EB%A7%88%EB%9D%BC%ED%86%A4.png",
        "https://mara1080.com/event/d243ad5f-f193-4e72-9c7e-c46969437cf8",
        "전국마라톤협회 공식 홈페이지", "2027 평창 대관령 알몸 마라톤대회 공식 배너", kind="poster",
    ),
    _cover(
        "official_gangwon", "official-2027-chuncheon-soyanggang-spring", "2027-03-27",
        "https://ccpmarathon.kr/spring/video/hero.jpg?v=2",
        "https://ccpmarathon.kr/spring/",
        "춘천 소양강마라톤 공식 홈페이지", "춘천 소양강마라톤 공식 메인 영상 이미지",
    ),
    _cover(
        "official_gangwon", "official-2027-oxfam-trailwalker", "2027-05-22",
        "https://cdn.imweb.me/upload/S20240627b646302bda144/2e723071be677.jpg",
        "https://www.oxfam.or.kr/media-releases/?bmode=view&idx=171374022",
        "옥스팜코리아 공식 보도자료", "2026 인제 옥스팜 트레일워커 현장 참고 사진",
    ),
    _cover(
        "official_gangwon", "official-2027-seorak-granfondo", "2027-05-29",
        "https://file.raceplan.co.kr/files/seorak/2027_bl2.jpg",
        "https://granfondo.co.kr/", "설악그란폰도 공식 홈페이지", "2027 설악그란폰도 공식 메인 이미지",
        kind="poster",
    ),
)


def upgrade() -> None:
    connection = op.get_bind()
    activities = sa.table(
        "activities", sa.column("source", sa.String()), sa.column("external_id", sa.String()),
        sa.column("category", sa.String()), sa.column("starts_at", sa.DateTime()),
        sa.column("metadata", sa.JSON()),
    )
    for source, external_id, day, cover in COVERS:
        edition = (
            activities.c.category == "event", activities.c.source == source,
            activities.c.external_id == external_id, activities.c.starts_at >= day,
            activities.c.starts_at < day + timedelta(days=1),
        )
        row = connection.execute(sa.select(activities.c.metadata).where(*edition)).one_or_none()
        if row is None:
            continue
        metadata = row.metadata if isinstance(row.metadata, dict) else {}
        connection.execute(activities.update().where(*edition).values(
            metadata=metadata | {"eventCover": cover, "eventCoverDate": day.isoformat()},
        ))


def downgrade() -> None:
    # Keep verified image links on previously published event records.
    pass
