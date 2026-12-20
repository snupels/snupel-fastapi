"""Publish organizer-announced 2027 events and refresh current participation guides."""

from datetime import datetime, time

from alembic import op
import sqlalchemy as sa


revision = "0056_sports_event_refresh"
down_revision = "0055_winter_event_photos"
branch_labels = None
depends_on = None

VERIFIED_ON = "2026-12-20"
SOURCE = "official_gangwon"
WINTER_TRAIL_URL = "https://daegwallyeongrun.com/ko/races/go-winter"
ICE_TREK_URL = "https://www.mcst.go.kr/site/s_culture/festival/festivalView.jsp?pRo=24&pSeq=12985"


def _guide(url, *, mode="registration", status="open", **details):
    return {
        "mode": mode, "status": status, "verifiedAt": VERIFIED_ON,
        "evidenceUrls": [url], **details,
    }


def _event(
    key, title, district, start, end, venue, organizer, url, summary, *,
    poster=None, evidence_url=None, **participation,
):
    starts_at = datetime.fromisoformat(start)
    metadata = {
        "eventType": "sports",
        "curationSource": "official_organizer",
        "curatedStartDate": starts_at.date().isoformat(),
        "officialSource": organizer,
        "participation": _guide(evidence_url or url, **participation),
    }
    if poster:
        metadata.update(imageType="poster", imageCaption=f"{title} 공식 행사 이미지")

    return {
        "source": SOURCE, "external_id": f"official-{key}", "category": "event",
        "region": "강원특별자치도", "sigun": district, "place_name": title, "address": venue,
        "starts_at": starts_at, "ends_at": datetime.combine(datetime.fromisoformat(end).date(), time(23, 59, 59)),
        "source_url": url, "summary": summary, "representative_image_url": poster, "metadata": metadata,
    }


EVENTS = (
    _event(
        "2027-para-nordic-ski", "제7회 회장배 전국장애인노르딕스키대회", "평창군",
        "2027-01-08", "2027-01-10", "평창 알펜시아 바이애슬론센터",
        "대한장애인노르딕스키연맹", "https://kpns.co.kr/bbs/board.php?bo_table=competition&wr_id=70",
        "알펜시아에서 열리는 장애인 노르딕스키 대회입니다. 첫날은 공식훈련과 대표자회의 일정입니다.",
        mode="spectator", status="check",
        eligibility="2026/27 시즌 선수등록을 마친 선수",
        note="등록 선수 참가 신청은 12월 28일 16시까지입니다. 관람 가능 여부는 연맹 공지를 확인하세요.",
    ),
    _event(
        "2027-taebaek-snow-trail", "스노우 트레일 런 태백 2027", "태백시",
        "2027-01-24T08:00:00", "2027-01-24", "태백 고원체육관 · 태백 운탄고도 일대",
        "태백시철인3종협회", "https://snowtrail.kr/",
        "태백 고원체육관을 출발해 눈 덮인 운탄고도 일대를 달리는 겨울 트레일 대회입니다.",
        poster="https://cdn.imweb.me/upload/S202411168d2a2157091e3/58a8dd3e5b887.png",
        evidence_url="https://snowtrail.kr/23",
        opensAt="2026-11-25T14:00:00+09:00", status="check", firstCome=True,
        programs="30K · 17K 트레일러닝",
        registrationGuide="공식 홈페이지의 종목 페이지에서 신청 가능 여부와 참가비를 확인하세요.",
        note="1월 23일 사전 프로그램과 필수 장비 목록은 공식 요강을 확인하세요.",
    ),
    _event(
        "2027-daegwallyeong-winter-marathon", "2027 평창 대관령 알몸 마라톤대회", "평창군",
        "2027-01-31T10:30:00", "2027-01-31", "평창 올림픽플라자 · 대관령면 축제길 33",
        "대관령면체육회 · 전국마라톤협회", "https://mara1080.com/event/d243ad5f-f193-4e72-9c7e-c46969437cf8",
        "평창 올림픽플라자에서 출발하는 겨울 도로 달리기 대회입니다. 5km와 10km 종목을 운영합니다.",
        opensAt="2026-11-19T10:00:00+09:00", status="check", firstCome=True,
        programs="5km · 10km", fee="5km 50,000원 · 10km 55,000원",
        eligibility="종목별 접수 연령과 복장 규정은 공식 요강을 확인하세요.",
        registrationGuide="전국마라톤협회 공식 대회 페이지에서 남은 자리와 접수 조건을 확인하세요.",
    ),
    _event(
        "2027-chuncheon-soyanggang-spring", "제2회 입춘대길 춘천 소양강마라톤대회", "춘천시",
        "2027-03-27T09:00:00", "2027-03-27", "춘천 소양강댐 하류 주차장",
        "강원도민일보 · 춘천시육상연맹", "https://ccpmarathon.kr/spring/",
        "소양강댐 하류에서 출발하는 봄 마라톤입니다. 5km와 10km 중 원하는 코스를 선택할 수 있습니다.",
        poster="https://ccpmarathon.kr/spring/img/og.jpg?v=5",
        opensAt="2026-12-02T08:00:00+09:00", closesAt="2027-02-12T18:00:00+09:00",
        firstCome=True, programs="5km · 10km", fee="종목 공통 50,000원",
        registrationGuide="공식 홈페이지에서 개인 또는 단체 참가 신청을 할 수 있습니다. 정원이 차면 접수가 일찍 끝납니다.",
    ),
    _event(
        "2027-oxfam-trailwalker", "2027 옥스팜 트레일워커", "인제군",
        "2027-05-22T06:00:00", "2027-05-23", "인제정중앙휴게소 · 인제군 일대",
        "옥스팜코리아", "https://www.oxfamtrailwalker.or.kr/ko/news/notice/29189",
        "4명이 한 팀이 되어 인제의 산길을 걷고, 구호 활동을 위한 기부금을 함께 모으는 대회입니다.",
        poster=(
            "https://asset.oxfamtrailwalker.or.kr/inline-images/"
            "%5B%EC%98%A5%EC%8A%A4%ED%8C%9C%5D%EC%B5%9C%EC%A2%85%ED%8F%AC%EC%8A%A4%ED%84%B0"
            "%28%EA%B5%AD%EB%AC%B8%29_261210.jpg"
        ),
        opensAt="2026-12-15T14:00:00+09:00", closesAt="2027-04-15T17:00:00+09:00",
        programs="25km · 50km · 100km, 4인 1팀",
        eligibility="만 19세 이상. 25km의 미성년 참가 조건은 공식 요강을 확인하세요.",
        fee="팀당 25K 15만원 · 50K 30만원 · 100K 50만원, 최소 기부금 50만원 별도",
        registrationGuide="1월 31일까지 얼리버드 등록, 2월 1일~4월 15일 17시 일반 등록입니다.",
        note="대회 전날 현장 등록이 진행됩니다. 팀별 필수 모금 마감은 4월 29일 17시입니다.",
    ),
    _event(
        "2027-seorak-granfondo", "2027 SENA 설악그란폰도", "인제군",
        "2027-05-29", "2027-05-29", "인제 상남생활체육공원",
        "인제군체육회 · 한국자전거연맹", "https://granfondo.co.kr/",
        "인제 상남면을 출발해 강원 산악도로를 달리는 장거리 자전거 대회입니다.",
        poster="https://file.raceplan.co.kr/files/seorak/2027_bl2.jpg",
        opensAt="2027-01-12T10:00:00+09:00",
        closesAt="2027-01-13T09:00:00+09:00",
        programs="장거리 도로 사이클",
        registrationGuide="일반 신청은 1월 12일 10시~13일 9시입니다. 신청자 결제는 13일 10시부터 선착순으로 진행됩니다.",
        note="신청과 결제 기간이 다릅니다. 코스와 참가비는 공식 홈페이지의 새 대회 요강을 확인하세요.",
    ),
)


def upgrade() -> None:
    connection = op.get_bind()
    activities = sa.table(
        "activities", sa.column("id", sa.Integer()), sa.column("category", sa.String()),
        sa.column("source", sa.String()), sa.column("external_id", sa.String()),
        sa.column("region", sa.String()), sa.column("sigun", sa.String()),
        sa.column("place_name", sa.String()), sa.column("address", sa.String()),
        sa.column("starts_at", sa.DateTime()), sa.column("ends_at", sa.DateTime()),
        sa.column("source_url", sa.Text()), sa.column("summary", sa.Text()),
        sa.column("representative_image_url", sa.Text()), sa.column("metadata", sa.JSON()),
    )
    for event in EVENTS:
        existing = connection.execute(sa.select(activities.c.id).where(
            activities.c.source == event["source"], activities.c.external_id == event["external_id"],
        )).scalar_one_or_none()
        if existing is None:
            connection.execute(activities.insert().values(event))

    existing_guides = (
        ("tourapi", "1882134", "2027-01-16", _guide(
            ICE_TREK_URL, mode="onsite", status="check", programs="한탄강 물윗길 트레킹",
            note="현장 여건에 따라 개방 구간이 달라질 수 있습니다.",
        )),
        (SOURCE, "official-2027-daegwallyeong-winter-trail", "2027-01-30", _guide(
            WINTER_TRAIL_URL, opensAt="2026-11-23T16:00:00+09:00", closesAt="2027-01-08T23:59:00+09:00",
            programs="트레일런 11K·5K · 선자령 트레킹 · 키즈런 600m·1.2km",
            fee="11K 80,000원 · 5K 50,000원 · 트레킹·키즈런 30,000원",
            registrationGuide="주최 측 페이지에서 종목을 고르고 도어투아웃에서 온라인 접수하세요.",
        )),
    )
    for source, external_id, start, guide in existing_guides:
        edition = (
            activities.c.source == source, activities.c.external_id == external_id,
            sa.func.date(activities.c.starts_at) == start, activities.c.category == "event",
        )
        row = connection.execute(sa.select(activities.c.metadata).where(*edition)).one_or_none()
        if row is not None:
            metadata = row.metadata if isinstance(row.metadata, dict) else {}
            connection.execute(activities.update().where(*edition).values(
                metadata=metadata | {"eventType": "sports", "participation": guide},
            ))


def downgrade() -> None:
    # Keep event IDs intact for users who saved these events.
    pass
