"""Publish the 2026–27 Gangwon winter programme from official notices."""

from datetime import datetime, time, timedelta

from alembic import op
import sqlalchemy as sa


revision = "0054_winter_events"
down_revision = "0053_stamp_image_keys"
branch_labels = None
depends_on = None

SOURCE = "official_gangwon"
VERIFIED_ON = "2026-12-05"


def _event(
    key, name, sigun, start, end, location, organizer, url, summary, *,
    event_type="festival", mode="onsite", status="check", tourapi_id=None, **guide,
):
    starts_at = datetime.fromisoformat(start)
    ends_at = datetime.combine(datetime.fromisoformat(end).date(), time(23, 59, 59))
    return {
        "external_id": tourapi_id or f"official-{key}",
        "category": "event",
        "region": "강원특별자치도",
        "sigun": sigun,
        "place_name": name,
        "address": location,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "source": "tourapi" if tourapi_id else SOURCE,
        "source_url": url,
        "summary": summary,
        "metadata": {
            "curationSource": "official_organizer",
            "curatedStartDate": starts_at.date().isoformat(),
            "eventType": event_type,
            "officialSource": organizer,
            "participation": {
                "mode": mode,
                "status": status,
                "verifiedAt": VERIFIED_ON,
                "evidenceUrls": [url],
                **guide,
            },
        },
    }


EVENTS = (
    _event(
        "2026-gangneung-ice-hockey", "스포츠클럽 디비전i리그 아이스하키 왕중왕전", "강릉시",
        "2026-12-03", "2026-12-06", "강릉하키센터",
        "대한아이스하키협회", "https://result.sports.or.kr/IH/INF201.do",
        "스포츠클럽 아이스하키 리그의 왕중왕전이 강릉하키센터에서 열립니다.",
        event_type="sports", mode="spectator",
        note="경기 시간과 관람 조건은 협회 및 경기장 안내를 확인해 주세요.",
    ),
    _event(
        "2026-inje-sunshine-tree", "인제 햇살마을 트리축제", "인제군",
        "2026-12-11", "2026-12-12", "인제군 남면 남전1리 햇살산림치유센터",
        "햇살마을 · 인제군청 게시판",
        "https://m.inje.go.kr/portal/participation/board?articleSeq=255974",
        "햇살마을에서 열리는 이틀간의 작은 크리스마스 축제입니다.",
        mode="spectator", note="11일 13:00~17:00, 12일 10:00~16:00에 운영합니다.",
    ),
    _event(
        "2026-pyeongchang-snowrun", "2026 평창 스노우런", "평창군",
        "2026-12-12T13:00", "2026-12-12", "평창 알펜시아 스키점프센터 일원",
        "평창관광문화재단", "https://order.doortoout.com/12/8/78",
        "알펜시아 스키점프센터에서 출발해 평창 동계올림픽 경기장과 700골프클럽 일대를 달립니다.",
        event_type="sports", mode="registration", status="closed",
        programs="챌린저 15km · 마스터 7.5km · 어린이·청소년 드림 100m",
        fee="챌린저 70,000원 · 마스터 50,000원 · 드림 15,000원",
        registrationGuide="온라인 참가 신청은 12월 4일에 마감됐습니다.",
    ),
    _event(
        "2026-pyeongchang-cross-country-fec", "FIS 크로스컨트리 스키 극동컵", "평창군",
        "2026-12-16", "2026-12-20", "평창 알펜시아 크로스컨트리센터",
        "국제스키스노보드연맹(FIS)",
        "https://www.fis-ski.com/DB/general/event-details.html?eventid=64440&seasoncode=2027&sectorcode=CC",
        "알펜시아 크로스컨트리센터에서 치러지는 국제 크로스컨트리 스키 대회입니다.",
        event_type="sports", mode="spectator",
        programs="경기일은 12월 16~17일과 19~20일입니다. 18일은 FIS 경기 일정에 포함되지 않습니다.",
        note="관람 가능 구역과 입장 조건은 경기장과 대회 공지를 확인해 주세요.",
        evidenceUrls=[
            "https://www.fis-ski.com/DB/general/event-details.html?eventid=64440&seasoncode=2027&sectorcode=CC",
            "https://www.fis-ski.com/DB/general/event-details.html?eventid=64442&seasoncode=2027&sectorcode=CC",
        ],
    ),
    _event(
        "2026-hoengseong-twinkle", "횡성 트윙클 크리스마스가든 축제", "횡성군",
        "2026-12-18", "2026-12-27", "횡성문화체육공원 · 횡성 3·1공원",
        "횡성문화관광재단 · 한국관광공사",
        "https://korean.visitkorea.or.kr/kfes/detail/fstvlDetail.do?cmsCntntsId=4181749",
        "횡성의 두 공원에 조명 산책로와 겨울 마켓, 포토존이 들어서는 야간 축제입니다.",
        mode="spectator", fee="입장 무료 · 마켓 상품 별도", tourapi_id="4181749",
        note="축제 기간 매일 17:00~21:00에 운영합니다.",
    ),
    _event(
        "2026-wonju-mirinae-night", "원주 혁신도시 미리내야행", "원주시",
        "2026-12-22", "2026-12-24", "원주시 반곡동 1902 미리내거리",
        "원주시",
        "https://www.wonju.go.kr/media/selectBbsNttView.do"
        "?bbsNo=145&key=3450&nttNo=497477&pageIndex=1&pageUnit=30&searchCnd=all",
        "원주 혁신도시 미리내거리에서 사흘 동안 열리는 연말 야간 행사입니다.",
        mode="spectator", note="행사 기간 매일 16:00~22:00에 운영합니다.",
    ),
    _event(
        "2026-gangneung-christmas", "제6회 강릉크리스마스겨울축제", "강릉시",
        "2026-12-23", "2026-12-27", "강릉 월화거리",
        "강릉시", "https://www.gn.go.kr/www/selectBbsNttView.do?bbsNo=12&key=258&nttNo=243954",
        "월화거리에서 크리스마스 마켓과 체험 부스, 공연을 만날 수 있습니다.",
        mode="spectator",
        note="월화거리·안목해변·강릉역의 경관조명은 본행사와 별도로 2027년 1월 9일까지 운영합니다.",
    ),
    _event(
        "2027-gangneung-sunrise", "강릉 정미년 해맞이와 주문진 도깨비 불꽃 축제", "강릉시",
        "2026-12-31", "2027-01-01", "주문진 도깨비 방파제 · 경포해변 · 정동진 모래시계공원",
        "강릉시 · 문화체육관광부",
        "https://www.mcst.go.kr/site/s_culture/festival/festivalView.jsp?pRo=5&pSeq=13573",
        "강릉 해안의 세 장소에서 새해를 맞습니다. 주문진 도깨비 방파제에서는 불꽃 축제가 열립니다.",
        mode="spectator", fee="무료", tourapi_id="674023",
        note="장소마다 프로그램과 진행 시간이 다릅니다. 방문할 장소의 공식 시간표를 확인해 주세요.",
    ),
    _event(
        "2027-pyeongchang-trout", "2027 평창송어축제", "평창군",
        "2027-01-01", "2027-01-31", "평창군 진부면 경강로 3562 · 오대천 일원",
        "평창송어축제위원회", "https://festival700.or.kr/",
        "진부면 오대천 일원에서 얼음 위 송어낚시와 텐트낚시 등 겨울 체험을 즐길 수 있습니다.",
        tourapi_id="386053",
        programs="얼음낚시 · 텐트낚시 · 실내낚시",
        registrationGuide="프로그램별 요금과 예약 여부는 공식 예약 안내를 확인해 주세요.",
        note="1월 31일은 오후 2시에 마칩니다.",
    ),
    _event(
        "2027-hongcheon-ice", "제15회 홍천강 꽁꽁축제", "홍천군",
        "2027-01-08", "2027-01-24", "홍천읍 신장대리 85 홍천강변",
        "홍천문화재단", "https://xn--9y5b95fmvab9w.kr/Home/H60000/H60100/html",
        "홍천강변에서 송어낚시와 겨울 체험을 즐기는 홍천의 겨울축제입니다.",
        programs="송어낚시 · 겨울 체험",
        note="09:00~17:30 운영. 프로그램별 운영·예매 안내는 주최 측 공지를 확인해 주세요.",
    ),
    _event(
        "2027-hwacheon-sancheoneo", "2027 얼음나라화천 산천어축제", "화천군",
        "2027-01-09", "2027-01-31", "화천군 화천읍 화천천 일원",
        "화천군 · 나라재단", "https://www.narafestival.com/01_icenara/",
        "화천천 일원에서 산천어 얼음낚시와 겨울 체험을 운영합니다.",
        tourapi_id="507599",
        programs="산천어 얼음낚시 · 겨울 체험",
        fee="얼음낚시 일반 25,000원, 우대 20,000원. 우대 대상과 증빙은 공식 요금표를 확인해 주세요.",
        registrationGuide="온라인 예약 일정과 방법은 12월 20일 이후 공식 홈페이지에 안내될 예정입니다.",
        evidenceUrls=[
            "https://www.narafestival.com/01_icenara/",
            "https://www.narafestival.com/01_icenara/?lang=ko&wr_id=89",
        ],
    ),
    _event(
        "2027-cheorwon-ice-trekking", "제15회 철원 한탄강 얼음트레킹 축제", "철원군",
        "2027-01-16", "2027-02-14", "철원 한탄강 물윗길 코스 일원",
        "철원군 · 철원문화재단", "https://www.cwg.go.kr/tour/contents.do?key=1853",
        "한탄강의 주상절리와 겨울 풍경을 걸으며 만나는 트레킹 축제입니다.",
        tourapi_id="1882134",
        programs="한탄강 물윗길 트레킹",
        note="매표소와 개방 구간은 현장 여건에 따라 달라질 수 있으니 공식 안내를 확인해 주세요.",
    ),
    _event(
        "2027-pyeongchang-cross-country-fec", "FIS 크로스컨트리 스키 극동컵 1월 대회", "평창군",
        "2027-01-23", "2027-01-24", "평창 알펜시아 크로스컨트리센터",
        "국제스키스노보드연맹(FIS)",
        "https://www.fis-ski.com/DB/general/event-details.html?eventid=64443&seasoncode=2027&sectorcode=CC",
        "알펜시아 크로스컨트리센터에서 열리는 1월 극동컵 경기입니다.",
        event_type="sports", mode="spectator",
        note="관람 가능 구역과 입장 조건은 경기장과 대회 공지를 확인해 주세요.",
    ),
    _event(
        "2027-pyeongchang-alpine-fec", "FIS 알파인스키 극동컵 평창", "평창군",
        "2027-01-25", "2027-02-04", "평창 모나 용평리조트 · 알펜시아리조트",
        "국제스키스노보드연맹(FIS)",
        "https://www.fis-ski.com/DB/general/event-details.html?eventid=63785&seasoncode=2027&sectorcode=AL",
        "평창의 두 리조트에서 남녀 대회전과 회전 경기가 네 차례 열립니다.",
        event_type="sports", mode="spectator",
        programs="용평 대회전 1월 25~26일·1월 31일~2월 1일 / 알펜시아 회전 1월 28~29일·2월 3~4일",
        note="표시한 경기일에만 경기가 열립니다. 관람 조건은 경기장과 대회 공지를 확인해 주세요.",
        evidenceUrls=[
            "https://www.fis-ski.com/DB/general/event-details.html?eventid=63785&seasoncode=2027&sectorcode=AL",
            "https://www.fis-ski.com/DB/general/event-details.html?eventid=63786&seasoncode=2027&sectorcode=AL",
            "https://www.fis-ski.com/DB/general/event-details.html?eventid=63787&seasoncode=2027&sectorcode=AL",
            "https://www.fis-ski.com/DB/general/event-details.html?eventid=64747&seasoncode=2027&sectorcode=AL",
        ],
    ),
    _event(
        "2027-daegwallyeong-snow", "제35회 대관령눈꽃축제", "평창군",
        "2027-01-29", "2027-02-09", "평창군 대관령면 대관령눈꽃축제장",
        "대관령눈꽃축제", "https://www.snowfestival.net/",
        "대관령의 설경 속에서 눈 조형물과 겨울 체험을 즐기는 축제입니다.",
        registrationGuide="프로그램별 예매와 요금은 2027년 공식 안내를 확인해 주세요.",
    ),
    _event(
        "2027-daegwallyeong-winter-trail", "대관령 겨울 트레일런·트레킹", "평창군",
        "2027-01-30", "2027-01-30", "평창군 대관령면 하늘목장",
        "국대레포츠", "https://daegwallyeongrun.com/ko/races/go-winter",
        "하늘목장의 겨울 능선을 달리거나 선자령까지 걷는 대회입니다.",
        event_type="sports", mode="registration", status="open",
        programs="스노우트레일런 11km·5km · 키즈런 1.2km·600m · 선자령 트레킹",
        registrationGuide="공식 대회 페이지에서 종목과 현재 신청 가능 여부를 확인해 주세요.",
    ),
    _event(
        "2027-national-para-winter-sports", "제24회 전국장애인동계체육대회", None,
        "2027-02-02", "2027-02-05", "강원특별자치도 일원 · 종목별 경기장",
        "경기도장애인체육회", "https://psg.or.kr/bbs/view.do?key=2410210040&pstSn=2611090002",
        "알파인스키, 아이스하키, 컬링 등 일곱 종목이 열리는 전국 대회입니다.",
        event_type="sports", mode="spectator",
        note="종목별 경기장과 관람 일정은 대회 공지를 확인해 주세요.",
    ),
    _event(
        "2027-national-winter-sports", "제108회 전국동계체육대회", None,
        "2027-02-17", "2027-02-20", "강원특별자치도 일원 · 종목별 경기장",
        "대한체육회",
        "https://www.sports.or.kr/sports/bbs/BMSR00017/view.do?boardId=73254&menuNo=200023",
        "빙상·스키·아이스하키·컬링 등 여러 동계 종목의 선수들이 참가하는 전국 대회입니다.",
        event_type="sports", mode="spectator",
        note="봅슬레이·스켈레톤 사전경기는 2월 12일 평창 올림픽슬라이딩센터에서 열립니다. "
        "관람 일정과 경기장은 종목별 공지를 확인해 주세요.",
    ),
)


def upgrade() -> None:
    connection = op.get_bind()
    activities = sa.table("activities", *[
        sa.column(name, kind) for name, kind in (
            ("id", sa.Integer()), ("category", sa.String()), ("source", sa.String()),
            ("external_id", sa.String()), ("region", sa.String()), ("sigun", sa.String()),
            ("place_name", sa.String()), ("address", sa.String()), ("starts_at", sa.DateTime()),
            ("ends_at", sa.DateTime()), ("source_url", sa.Text()), ("summary", sa.Text()),
            ("metadata", sa.JSON()),
        )
    ])
    for event in EVENTS:
        day = event["starts_at"].replace(hour=0, minute=0)
        existing = connection.execute(sa.select(activities.c.id, activities.c.metadata).where(
            activities.c.category == "event",
            sa.or_(
                sa.and_(activities.c.source == event["source"], activities.c.external_id == event["external_id"]),
                sa.and_(
                    activities.c.place_name == event["place_name"],
                    activities.c.starts_at >= day,
                    activities.c.starts_at < day + timedelta(days=1),
                ),
            ),
        ).order_by(
            sa.case((activities.c.source == event["source"], 0), else_=1), activities.c.id,
        ).limit(1)).mappings().first()
        if existing:
            previous = existing["metadata"] if isinstance(existing["metadata"], dict) else {}
            connection.execute(activities.update().where(activities.c.id == existing["id"]).values(
                metadata=previous | event["metadata"],
                source_url=event["source_url"],
            ))
        else:
            connection.execute(activities.insert().values(event))


def downgrade() -> None:
    # Events may already be bookmarked, so leave their rows and IDs intact.
    pass
