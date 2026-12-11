"""Haversine distance helpers (pure SQL, no PostGIS required)."""

import math

from sqlalchemy import ColumnElement, Double, func, literal

EARTH_RADIUS_KM = 6371.0088
KM_PER_DEGREE_LAT = 111.32


def haversine_km(lat: float, lng: float, lat_col, lng_col) -> ColumnElement[float]:
    lat_p = literal(lat, Double)
    lng_p = literal(lng, Double)
    dlat = func.radians(lat_col - lat_p)
    dlng = func.radians(lng_col - lng_p)
    a = func.power(func.sin(dlat / 2), 2) + func.cos(func.radians(lat_p)) * func.cos(
        func.radians(lat_col)
    ) * func.power(func.sin(dlng / 2), 2)
    return 2 * EARTH_RADIUS_KM * func.asin(func.sqrt(func.least(literal(1.0, Double), a)))


def bounding_box(lat: float, lng: float, radius_km: float) -> tuple[float, float, float, float] | None:
    """Cheap pre-filter (uses the lat/lng index) before the exact Haversine check.

    Returns (min_lat, max_lat, min_lng, max_lng) or None near the poles/antimeridian.
    """
    dlat = radius_km / KM_PER_DEGREE_LAT
    cos_lat = math.cos(math.radians(lat))
    if cos_lat < 0.01:
        return None
    dlng = radius_km / (KM_PER_DEGREE_LAT * cos_lat)
    min_lng, max_lng = lng - dlng, lng + dlng
    if min_lng < -180 or max_lng > 180:
        return max(-90.0, lat - dlat), min(90.0, lat + dlat), -180.0, 180.0
    return max(-90.0, lat - dlat), min(90.0, lat + dlat), min_lng, max_lng
