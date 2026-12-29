from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, exists, func, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Activity, CollectedStamp, Course, CourseStamp, Passport, Stamp, SyncState
from app.models import ActivityCategory
from app.repositories.base import CrudRepository, dumped
from app.repositories.course import CourseRepository
from app.recommendation_sports import recommendation_sport_names
from app.place_quality import GANGWON_DISTRICTS, OTHER_PROVINCE_PATTERN, VERIFIED_PLACE_NAMES


def _address_key(column):
    value = func.coalesce(column, "")
    for prefix in ("강월특별자치도", "강원특별자치도", "강원도"):
        value = func.replace(value, prefix, "")
    return func.replace(func.replace(value, " ", ""), "\t", "")


def _discovery_quality():
    address = func.trim(func.coalesce(Activity.address, ""))
    district = func.trim(func.coalesce(Activity.sigun, ""))
    outside = or_(
        address.regexp_match(OTHER_PROVINCE_PATTERN),
        and_(district.regexp_match(r"^[가-힣]+[시군]$"), district.not_in(GANGWON_DISTRICTS)),
    )
    other = aliased(Activity, name="same_place")
    this_has_stamp = exists().where(Stamp.activity_id == Activity.id).correlate(Activity)
    other_has_stamp = exists().where(Stamp.activity_id == other.id).correlate(other)
    this_rank = case((Activity.source == "gangwon_marine_facility", 0), else_=1)
    other_rank = case((other.source == "gangwon_marine_facility", 0), else_=1)
    def name_key(column):
        compact = func.replace(column, " ", "")
        return case(*[(compact.in_(names), names[0]) for names in VERIFIED_PLACE_NAMES],
                    else_=compact)

    preferred = or_(
        and_(other_has_stamp, ~this_has_stamp),
        and_(other_has_stamp == this_has_stamp, or_(
            other_rank < this_rank, and_(other_rank == this_rank, other.id < Activity.id),
        )),
    )
    same_place = exists(select(other.id).where(
        other.id != Activity.id,
        other.category == ActivityCategory.sports,
        other.is_active.is_(True), other.upstream_visible.is_(True),
        or_(other.ends_at.is_(None), other.ends_at >= datetime.now(
            ZoneInfo("Asia/Seoul")
        ).replace(tzinfo=None)),
        name_key(other.place_name) == name_key(Activity.place_name),
        other.sigun == Activity.sigun,
        _address_key(other.address) == _address_key(Activity.address),
        preferred,
    )).correlate(Activity)
    duplicate = and_(
        Activity.category == ActivityCategory.sports,
        func.replace(Activity.place_name, " ", "").in_(
            [name for names in VERIFIED_PLACE_NAMES for name in names]
        ),
        # Full building addresses only; do not merge locations known only to city/town level.
        address.regexp_match(r"[0-9]+"),
        same_place,
    )
    return and_(~outside, ~func.coalesce(duplicate, False))


class ActivityRepository(CrudRepository):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Activity, self._values)

    @staticmethod
    def _values(body):
        values = dumped(body)
        for key in ("representative_image_url", "source_url"):
            if values.get(key) is not None:
                values[key] = str(values[key])
        if "metadata" in values:
            values["source_metadata"] = values.pop("metadata")
        return values

    @staticmethod
    def _available(*, include_ended_events: bool = False):
        now = datetime.now(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
        dates = [Activity.ends_at.is_(None), Activity.ends_at >= now]
        if include_ended_events:
            dates.append(Activity.category == ActivityCategory.event)
        return and_(
            Activity.visible(),
            _discovery_quality(),
            or_(*dates),
        )

    async def list(self, *, offset: int = 0, limit: int = 20) -> list[Activity]:
        return list(
            await self.session.scalars(
                select(Activity)
                .where(self._available())
                .order_by(Activity.id)
                .offset(offset)
                .limit(limit)
            )
        )

    async def get(self, item_id: int):
        return await self.session.scalar(
            select(Activity).where(Activity.id == item_id, self._available(include_ended_events=True))
        )

    async def explore(
        self,
        *,
        region: str | None,
        sigun: str | None,
        sport: str | None,
        theme: str | None,
        mission: bool | None,
        categories: tuple[str, ...] = ("sports",),
        sports_events_only: bool = False,
        offset: int = 0,
        limit: int = 20,
        q: str | None = None,
    ):
        activity_ids = (
            select(Activity.id)
            .where(Activity.category.in_(categories), self._available())
        )
        if sports_events_only:
            activity_ids = activity_ids.where(or_(
                func.trim(Activity.sport_name) != "",
                Activity.source_metadata["eventType"].as_string() == "sports",
            ))
        published_course = (
            select(CourseStamp.id)
            .select_from(Stamp)
            .join(CourseStamp, CourseStamp.stamp_id == Stamp.id)
            .join(Course, Course.id == CourseStamp.course_id)
            .where(
                Stamp.activity_id == Activity.id,
                Course.is_published.is_(True),
                CourseRepository._visible_course(),
            )
            .correlate(Activity)
        )
        if region:
            activity_ids = activity_ids.where(Activity.region == region)
        if sigun:
            activity_ids = activity_ids.where(Activity.sigun == sigun)
        if sport:
            activity_ids = activity_ids.where(Activity.sport_name == sport)
        if theme:
            activity_ids = activity_ids.where(
                published_course.where(Course.theme == theme).exists()
            )
        if mission is True:
            activity_ids = activity_ids.where(published_course.exists())
        elif mission is False:
            activity_ids = activity_ids.where(~published_course.exists())
        if q:
            activity_ids = activity_ids.where(
                or_(
                    Activity.place_name.contains(q),
                    Activity.sport_name.contains(q),
                    Activity.summary.contains(q),
                    Activity.address.contains(q),
                    Activity.sigun.contains(q),
                )
            )
        result_order = (Activity.id,)
        if categories == ("event",):
            result_order = (Activity.starts_at.is_(None), Activity.starts_at, Activity.id)
        if categories == ("sports",):
            activity_ids = activity_ids.order_by(
                published_course.exists().desc(),
                func.coalesce(Activity.last_synced_at, Activity.created_at).desc(),
                Activity.id,
            )
        else:
            activity_ids = activity_ids.order_by(*result_order)
        activity_ids = activity_ids.offset(offset).limit(limit).subquery()
        query = (
            select(Activity, Course.theme)
            .join(activity_ids, activity_ids.c.id == Activity.id)
            .outerjoin(Stamp, Stamp.activity_id == Activity.id)
            .outerjoin(CourseStamp, CourseStamp.stamp_id == Stamp.id)
            .outerjoin(
                Course,
                and_(Course.id == CourseStamp.course_id, Course.is_published.is_(True)),
            )
            .order_by(*result_order)
        )
        if theme:
            query = query.where(Course.theme == theme)
        return (await self.session.execute(query)).all()

    async def map_items(
        self,
        *,
        south: float,
        west: float,
        north: float,
        east: float,
        category: ActivityCategory | None,
        sport: str | None,
        mission: bool | None,
        limit: int,
    ):
        activity_ids = select(Activity.id).where(
            self._available(),
            Activity.latitude.is_not(None),
            Activity.longitude.is_not(None),
            Activity.latitude.between(south, north),
            Activity.longitude.between(west, east),
        )
        published_course = (
            select(CourseStamp.id)
            .select_from(Stamp)
            .join(CourseStamp, CourseStamp.stamp_id == Stamp.id)
            .join(Course, Course.id == CourseStamp.course_id)
            .where(Stamp.activity_id == Activity.id, Course.is_published.is_(True))
            .where(CourseRepository._visible_course())
            .correlate(Activity)
        )
        if category:
            activity_ids = activity_ids.where(Activity.category == category)
        if sport:
            activity_ids = activity_ids.where(Activity.sport_name == sport)
        if mission is True:
            activity_ids = activity_ids.where(published_course.exists())
        elif mission is False:
            activity_ids = activity_ids.where(~published_course.exists())
        activity_ids = activity_ids.order_by(Activity.id).limit(limit).subquery()
        query = (
            select(Activity.id, Activity.category, Activity.place_name, Activity.sport_name,
                   Activity.latitude, Activity.longitude, published_course.exists().label("has_mission"))
            .join(activity_ids, activity_ids.c.id == Activity.id)
            .order_by(Activity.id)
        )
        return (await self.session.execute(query)).mappings().all()

    async def recommendation_candidates(
        self,
        region: str,
        sigun: str | None,
        sport: str | None,
        theme: str,
        limit: int = 60,
        *,
        require_stamp: bool = False,
        user_id: int | None = None,
    ):
        theme_match = exists().where(
            Stamp.activity_id == Activity.id,
            CourseStamp.stamp_id == Stamp.id,
            Course.id == CourseStamp.course_id,
            Course.is_published.is_(True),
            CourseRepository._visible_course(),
            Course.theme == theme,
        )
        sport_match = func.lower(func.trim(Activity.sport_name)).in_(
            sorted(recommendation_sport_names(sport))
        ) if sport else True
        query = select(
            Activity,
            theme_match.label("theme_match"),
            sport_match.label("sport_match") if sport else literal(True),
        ).where(self._available(), Activity.region == region)
        if sigun:
            query = query.where(Activity.sigun == sigun)
        if require_stamp:
            query = query.where(exists().where(Stamp.activity_id == Activity.id))
        if user_id is not None:
            visited = (
                exists()
                .where(
                    Passport.user_id == user_id,
                    CollectedStamp.passport_id == Passport.id,
                    CollectedStamp.stamp_id == Stamp.id,
                    Stamp.activity_id == Activity.id,
                )
                .correlate(Activity)
            )
            query = query.where(~visited)
        # Reserve candidate capacity for sports before filling it with scenery.
        ordering = [(Activity.category == ActivityCategory.sports).desc(), theme_match.desc(), Activity.id]
        if sport:
            ordering.insert(0, sport_match.desc())
        primary_limit = max(1, limit // 2) if not require_stamp else limit
        rows = list((await self.session.execute(query.order_by(*ordering).limit(primary_limit))).all())
        if not require_stamp:
            # A busy surfing district must not fill every candidate slot with surf schools.
            content_type = func.json_unquote(func.json_extract(Activity.source_metadata, "$.contenttypeid"))
            for types, capacity in ((["39"], max(1, limit // 5)), (["12", "14"], max(1, limit - primary_limit - limit // 5))):
                support = query.where(content_type.in_(types), Activity.category != ActivityCategory.sports)
                rows.extend((await self.session.execute(support.order_by(*ordering).limit(capacity))).all())
        unique = {}
        for activity, matches_theme, matches_sport in rows:
            activity.recommendation_theme_match = matches_theme
            activity.recommendation_sport_match = matches_sport
            unique[activity.id] = activity
        return list(unique.values())

    async def _sync_items(self, source: str, items: list[dict], synced_at: datetime, *, full: bool) -> int:
        existing = {
            row.external_id: row
            for row in await self.session.scalars(select(Activity).where(Activity.source == source))
        }
        seen = set()
        for values in items:
            external_id = values["external_id"]
            if not external_id:
                raise ValueError(f"{source} item is missing an external ID")
            seen.add(external_id)
            row = existing.get(external_id)
            metadata = values.get("source_metadata") or {}
            previous_metadata = row.source_metadata or {} if row else {}
            if (source == "tourapi" and metadata.get("hiking_lookup_failed")
                    and previous_metadata.get("hiking_routes")):
                # A transient detail lookup failure must not erase verified API routes.
                values = values | {
                    "sport_name": row.sport_name, "category": row.category,
                    "summary": row.summary,
                    "source_metadata": previous_metadata | metadata,
                }
            if (source == "tourapi" and values["category"] == "event"
                    and previous_metadata.get("curationSource") == "official_organizer"):
                # Organizer-verified participation notes supplement the API;
                # refreshing upstream fields must not erase these annotations.
                curated_date = previous_metadata.get("curatedStartDate")
                starts_at = values.get("starts_at")
                if not curated_date or (starts_at and starts_at.date().isoformat() == curated_date):
                    curated = {
                        key: previous_metadata[key]
                        for key in ("participation", "eventType", "officialSource", "curationSource", "curatedStartDate")
                        if key in previous_metadata
                    }
                    previous_image = getattr(row, "representative_image_url", None)
                    if values.get("representative_image_url", previous_image) == previous_image:
                        curated |= {
                            key: previous_metadata[key]
                            for key in ("imageCaption", "imageType")
                            if key in previous_metadata
                        }
                    values = values | {"source_metadata": metadata | curated}
                    if curated_date:
                        values |= {
                            key: getattr(row, key) for key in ("place_name", "address", "summary", "source_url")
                            if getattr(row, key, None) is not None
                        }
            if source == "tourapi" and values["category"] == "event":
                starts_at = values.get("starts_at")
                if starts_at and starts_at.date().isoformat() == previous_metadata.get("eventCoverDate"):
                    values["source_metadata"] = values["source_metadata"] | {
                        key: previous_metadata[key]
                        for key in ("eventCover", "eventCoverDate")
                        if key in previous_metadata
                    }
                if starts_at and starts_at.date().isoformat() == previous_metadata.get("imageEventDate"):
                    values["representative_image_url"] = row.representative_image_url
                    values["source_metadata"] = values["source_metadata"] | {
                        key: previous_metadata[key]
                        for key in ("imageEventDate", "imageAttribution", "imageCaption", "imageType")
                        if key in previous_metadata
                    }
            values = values | {
                "source": source,
                "last_synced_at": synced_at,
                "is_active": True,
            }
            if source == "tourapi":
                values["upstream_visible"] = values.get(
                    "upstream_visible", getattr(row, "upstream_visible", True)
                )
            values["category"] = ActivityCategory(values["category"])
            if row:
                for key, value in values.items():
                    setattr(row, key, value)
            else:
                row = Activity(**values)
                self.session.add(row)
                existing[external_id] = row
        if full:
            for external_id, row in existing.items():
                if external_id not in seen:
                    row.is_active = False
        await self.session.flush()
        return len(items)

    async def sync_source(self, source: str, items: list[dict], synced_at: datetime) -> int:
        return await self._sync_items(source, items, synced_at, full=True)

    async def sync_changes(self, source: str, items: list[dict], synced_at: datetime) -> int:
        return await self._sync_items(source, items, synced_at, full=False)

    async def hide_upstream_ids(self, source: str, external_ids: set[str]) -> None:
        if external_ids:
            await self.session.execute(
                update(Activity)
                .where(Activity.source == source, Activity.external_id.in_(external_ids))
                .values(upstream_visible=False)
            )
            await self.session.flush()

    async def sync_state(self, source: str) -> SyncState | None:
        return await self.session.get(SyncState, source)

    async def record_sync(self, source: str, *, day: date | None, count: int) -> None:
        row = await self.sync_state(source)
        if row is None:
            row = SyncState(source=source)
            self.session.add(row)
        row.last_success_date = day
        row.last_success_at = datetime.now(ZoneInfo("Asia/Seoul")).replace(tzinfo=None)
        row.item_count = count
        row.last_error = None
        await self.session.flush()

    async def record_sync_error(self, source: str, error: str) -> None:
        row = await self.sync_state(source)
        if row is None:
            row = SyncState(source=source)
            self.session.add(row)
        row.last_error = error[:2000]
        await self.session.flush()

    async def sports_dedup_candidates(self) -> tuple[list[Activity], set[int]]:
        rows = list(
            await self.session.scalars(
                select(Activity).where(
                    Activity.category == ActivityCategory.sports,
                    Activity.visible(),
                    Activity.source.is_not(None),
                )
            )
        )
        protected_ids = set(
            await self.session.scalars(select(Stamp.activity_id).distinct())
        )
        return rows, protected_ids

    async def deactivate_activity_ids(self, activity_ids: set[int]) -> int:
        if not activity_ids:
            return 0
        await self.session.execute(
            update(Activity)
            .where(Activity.id.in_(activity_ids))
            .values(is_active=False)
        )
        await self.session.flush()
        return len(activity_ids)
