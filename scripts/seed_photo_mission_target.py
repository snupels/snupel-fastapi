"""Provide the original photo-mission targets when rebuilding from an empty DB."""

from sqlalchemy import text


def photo_mission_target(connection, mission):
    connection.execute(text(
        "INSERT INTO activities (category, region, sigun, place_name, source, external_id) "
        "SELECT 'sports', '강원특별자치도', :region, :title, :source, :externalId "
        "WHERE NOT EXISTS (SELECT 1 FROM activities WHERE source = :source "
        "AND external_id = :externalId)"
    ), mission)
    activity = connection.execute(text(
        "SELECT id, representative_image_url FROM activities "
        "WHERE source = :source AND external_id = :externalId AND is_active = 1"
    ), mission).mappings().one()
    connection.execute(text(
        "INSERT INTO stamps (activity_id, stamp_catalog_id, description) "
        "SELECT :activity, sc.id, :proof FROM stamp_catalog sc "
        "LEFT JOIN stamps s ON s.stamp_catalog_id = sc.id "
        "WHERE sc.region_ko = :region AND sc.sport_en = :sport AND s.id IS NULL"
    ), {**mission, "activity": activity["id"]})
    stamp = connection.execute(text(
        "SELECT s.id FROM stamps s JOIN stamp_catalog sc ON sc.id = s.stamp_catalog_id "
        "WHERE sc.region_ko = :region AND sc.sport_en = :sport"
    ), mission).scalar_one()
    return activity, stamp
