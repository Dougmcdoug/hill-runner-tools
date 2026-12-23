"""Atmospheric physics and scoring engine for the Clag & Inversion Hill Finder.

Estimates Lifting Condensation Level (LCL) cloud base height, inspects
pressure-level temperature/humidity profiles for thermal inversions, and
classifies each hill into actionable hillwalking/fell-running visibility bands.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from hill_tool.core.geo import cardinal_direction, estimate_drive_minutes
from hill_tool.core.models import Coordinates, Hill, WeatherSnapshot

# Espy's equation coefficient: LCL rises ~125 m per 1 °C of dew-point spread.
_LCL_METRES_PER_DEGREE_C = 125.0

# Standard atmospheric environmental lapse rate (~6.5 °C drop per 1000 m).
_STANDARD_LAPSE_RATE_C_PER_M = 0.0065
_MOIST_LAPSE_RATE_C_PER_M = 0.0055


class ClagStatus(str, Enum):
    """Summit visibility classification relative to cloud base and inversions."""

    INVERSION = "Potential Inversion"
    CLEAR = "Clear Summit"
    BROKEN = "Broken / Marginal"
    CLAG = "In the Clag"

    @property
    def color_hex(self) -> str:
        """Return the UI badge and Leaflet marker hex colour for this status."""
        return {
            ClagStatus.INVERSION: "#f59e0b",  # Warm gold — above the cloud sea
            ClagStatus.CLEAR: "#10b981",  # Emerald — clear views
            ClagStatus.BROKEN: "#3b82f6",  # Sky blue — in and out of cloud
            ClagStatus.CLAG: "#64748b",  # Slate grey — hill fog / clag
        }[self]

    @property
    def icon_name(self) -> str:
        """Return the Material icon name for this status."""
        return {
            ClagStatus.INVERSION: "wb_sunny",
            ClagStatus.CLEAR: "visibility",
            ClagStatus.BROKEN: "partly_cloudy_day",
            ClagStatus.CLAG: "cloud",
        }[self]


class InversionMetrics(BaseModel):
    """Intermediate upper-air thermal inversion diagnostic.

    Attributes:
        has_thermal_inversion: ``True`` if temperature increases or stays nearly
            isothermal with altitude above the surface grid level.
        strength_c: Peak warming (in °C) detected across an inverted layer.
        lid_altitude_m: Estimated altitude (m ASL) of the inversion base/lid.
        upper_air_rh_pct: Representative relative humidity (%) above the lid.
    """

    has_thermal_inversion: bool = False
    strength_c: float = 0.0
    lid_altitude_m: float | None = None
    upper_air_rh_pct: float | None = None


class HillClagAssessment(BaseModel):
    """Complete Clag & Inversion evaluation for a single hill at one forecast hour.

    Attributes:
        hill: Evaluated ``Hill`` object.
        snapshot: Underlying ``WeatherSnapshot`` used for analysis.
        status: Resulting ``ClagStatus`` classification.
        cloud_base_m: Estimated LCL cloud base altitude above sea level (m).
        cloud_margin_m: ``cloud_base_m - hill.elevation_m``. Positive means the
            summit sits below cloud base; negative means above cloud base.
        inversion_score: Likelihood (0-100) of standing above a valley cloud sea.
        view_score: Overall recommendation score (0-100) favouring inversions,
            clear summits, and manageable winds.
        summit_temp_c: Estimated air temperature at summit elevation (°C).
        summit_wind_kmh: Estimated wind speed at summit elevation (km/h).
        summit_wind_dir: 16-point compass wind direction (e.g., ``"WSW"``).
        summit_wind_chill_c: Feels-like summit temperature accounting for wind (°C).
        wind_advisory: Plain-English UK mountain wind rating.
        freezing_level_m: Estimated 0 °C isotherm altitude (m ASL).
        inversion: Detailed ``InversionMetrics`` diagnostic.
        explanation: Concise human-readable rationale for the classification.
        drive_minutes: Estimated driving time from the selected origin, if any.
    """

    hill: Hill
    snapshot: WeatherSnapshot
    status: ClagStatus
    cloud_base_m: int
    cloud_margin_m: int
    inversion_score: int = Field(..., ge=0, le=100)
    view_score: int = Field(..., ge=0, le=100)
    summit_temp_c: float
    summit_wind_kmh: float
    summit_wind_dir: str
    summit_wind_chill_c: float
    wind_advisory: str
    freezing_level_m: int | None = None
    inversion: InversionMetrics
    explanation: str
    weather_label: str = ""
    drive_minutes: int | None = None


# WMO weather codes indicating active fog, snow, or heavy precipitation.
_WMO_FOG_CODES: frozenset[int] = frozenset({45, 48})
_WMO_SNOW_CODES: frozenset[int] = frozenset({71, 73, 75, 77, 85, 86})
_WMO_RAIN_CODES: frozenset[int] = frozenset({53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99})

_WMO_LABELS: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Freezing fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Dense drizzle",
    56: "Freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Light rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Heavy freezing rain",
    71: "Light snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Rain showers",
    81: "Moderate showers",
    82: "Heavy showers",
    85: "Light snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm w/ hail",
    99: "Heavy thunderstorm",
}


def describe_weather_code(code: int | None) -> str:
    """Translate a WMO weather interpretation code into a concise label.

    Args:
        code: Integer WMO weather code from Open-Meteo, or ``None``.

    Returns:
        Human-readable condition string (empty string if unknown/absent).
    """
    if code is None:
        return ""
    return _WMO_LABELS.get(code, f"WMO {code}")


def estimate_cloud_base_m(snapshot: WeatherSnapshot) -> float:
    """Estimate cloud base altitude (m ASL) from LCL and upper-air saturation.

    Combines Espy's Lifting Condensation Level approximation
    (``model_elevation_m + 125 * (T - Td)``) with direct upper-air saturation
    checks across pressure levels (950/925/850 hPa). If a pressure level shows
    saturated air (RH >= 90%) or dense model cloud (>= 65%), the cloud base is
    pulled down to reflect the actual cloudy layer—preventing high model
    terrain elevations from artificially hiding low hill cloud.

    Args:
        snapshot: Meteorological conditions at the model grid elevation.

    Returns:
        Estimated cloud base altitude in metres above sea level.
    """
    dew_point_spread = max(0.0, snapshot.temperature_2m_c - snapshot.dew_point_2m_c)
    lcl_agl = _LCL_METRES_PER_DEGREE_C * dew_point_spread
    lcl_asl = snapshot.model_elevation_m + lcl_agl

    # Inspect upper-air pressure levels for direct saturation/cloud presence.
    lowest_saturated_alt: float | None = None
    for level in sorted(snapshot.pressure_levels, key=lambda s: s.altitude_m):
        is_saturated = (
            level.relative_humidity_pct is not None and level.relative_humidity_pct >= 90.0
        )
        is_cloudy = level.cloud_cover_pct is not None and level.cloud_cover_pct >= 65.0
        if is_saturated or is_cloudy:
            lowest_saturated_alt = level.altitude_m
            break

    if lowest_saturated_alt is not None:
        return min(lcl_asl, lowest_saturated_alt)
    return lcl_asl


def _estimate_summit_rh_and_cloud(
    hill: Hill,
    snapshot: WeatherSnapshot,
) -> tuple[float | None, float | None]:
    """Interpolate relative humidity and cloud cover at the hill's summit height.

    Args:
        hill: Target ``Hill`` with summit elevation.
        snapshot: Forecast snapshot with optional pressure-level samples.

    Returns:
        Tuple ``(summit_rh_pct, summit_cloud_pct)`` where either element may be
        ``None`` if pressure-level data is unavailable.
    """
    rh_pts: list[tuple[float, float]] = [
        (snapshot.model_elevation_m, snapshot.relative_humidity_2m_pct)
    ]
    cloud_pts: list[tuple[float, float]] = []

    for level in sorted(snapshot.pressure_levels, key=lambda s: s.altitude_m):
        if level.relative_humidity_pct is not None:
            rh_pts.append((level.altitude_m, level.relative_humidity_pct))
        if level.cloud_cover_pct is not None:
            cloud_pts.append((level.altitude_m, level.cloud_cover_pct))

    rh_pts.sort(key=lambda p: p[0])
    cloud_pts.sort(key=lambda p: p[0])
    target_z = float(hill.elevation_m)

    def _interp(points: list[tuple[float, float]]) -> float | None:
        if not points:
            return None
        if len(points) == 1:
            return points[0][1] if abs(target_z - points[0][0]) <= 250.0 else None
        if target_z <= points[0][0]:
            return points[0][1] if (points[0][0] - target_z) <= 250.0 else None
        for (z1, v1), (z2, v2) in zip(points, points[1:], strict=False):
            if z1 <= target_z <= z2 and z2 > z1:
                return v1 + ((target_z - z1) / (z2 - z1)) * (v2 - v1)
        return points[-1][1] if (target_z - points[-1][0]) <= 250.0 else None

    return _interp(rh_pts) if len(rh_pts) >= 2 else None, _interp(cloud_pts)


def detect_thermal_inversion(snapshot: WeatherSnapshot) -> InversionMetrics:
    """Inspect pressure-level air temperatures for a thermal inversion aloft.

    Compares temperature across ``model_elevation_m`` and any higher isobaric
    levels (950 hPa, 925 hPa, 850 hPa). Under normal UK conditions temperature
    falls roughly 6.5 °C per 1000 m; warming or near-zero cooling with height
    signals a temperature inversion lid capable of trapping valley cloud.

    Args:
        snapshot: Point-in-time weather data including optional ``pressure_levels``.

    Returns:
        ``InversionMetrics`` summarising inversion presence, strength, and lid height.
    """
    # Build ascending vertical profile starting at the model surface elevation.
    profile: list[tuple[float, float, float | None]] = [
        (
            snapshot.model_elevation_m,
            snapshot.temperature_2m_c,
            snapshot.relative_humidity_2m_pct,
        )
    ]
    for level in sorted(snapshot.pressure_levels, key=lambda s: s.altitude_m):
        if level.altitude_m > snapshot.model_elevation_m + 50.0:
            profile.append((level.altitude_m, level.temperature_c, level.relative_humidity_pct))

    if len(profile) < 2:
        return InversionMetrics()

    max_warming = 0.0
    lid_altitude: float | None = None
    has_inversion = False

    # Scan adjacent altitude pairs for warming or strongly isothermal layers.
    for (z_low, t_low, _), (z_high, t_high, _) in zip(profile, profile[1:], strict=False):
        dz = z_high - z_low
        if dz <= 0:
            continue
        dt = t_high - t_low
        lapse_rate = dt / dz  # Positive means warming with height.

        if dt > 0.3:
            has_inversion = True
            if dt > max_warming:
                max_warming = dt
                # Cloud top typically sits near the lower-middle portion of the warm nose.
                lid_altitude = z_low + dz * 0.45
        elif lapse_rate > -0.0015 and snapshot.pressure_msl_hpa >= 1020.0:
            # Isothermal anticyclonic lid can still trap low stratus/mist.
            has_inversion = True
            if lid_altitude is None:
                lid_altitude = z_low + dz * 0.55

    # Grab upper-air humidity (prefer 850 hPa, falling back to highest available level).
    upper_rh = next(
        (rh for _, _, rh in reversed(profile[1:]) if rh is not None),
        None,
    )

    return InversionMetrics(
        has_thermal_inversion=has_inversion,
        strength_c=round(max_warming, 1),
        lid_altitude_m=round(lid_altitude, 0) if lid_altitude is not None else None,
        upper_air_rh_pct=round(upper_rh, 1) if upper_rh is not None else None,
    )


def estimate_summit_temperature_c(hill: Hill, snapshot: WeatherSnapshot) -> float:
    """Estimate air temperature (°C) at the hill's true summit elevation.

    Interpolates directly from upper-air pressure levels when available so
    summits sitting inside a warm inversion nose reflect the warmer air aloft;
    otherwise applies an environmental lapse rate from ``model_elevation_m``.

    Args:
        hill: Target ``Hill`` with true summit elevation.
        snapshot: Forecast snapshot for the hill's grid cell.

    Returns:
        Estimated summit air temperature rounded to 1 decimal place.
    """
    profile: list[tuple[float, float]] = [
        (snapshot.model_elevation_m, snapshot.temperature_2m_c)
    ]
    for level in sorted(snapshot.pressure_levels, key=lambda s: s.altitude_m):
        if level.altitude_m > snapshot.model_elevation_m + 30.0:
            profile.append((level.altitude_m, level.temperature_c))

    target_z = float(hill.elevation_m)

    # Piecewise linear interpolation if the summit falls within the profile span.
    if len(profile) >= 2 and profile[0][0] <= target_z <= profile[-1][0]:
        for (z1, t1), (z2, t2) in zip(profile, profile[1:], strict=False):
            if z1 <= target_z <= z2 and z2 > z1:
                ratio = (target_z - z1) / (z2 - z1)
                return round(t1 + ratio * (t2 - t1), 1)

    # Extrapolate using moist lapse rate in cloudy/damp air, dry lapse rate otherwise.
    lapse = (
        _MOIST_LAPSE_RATE_C_PER_M
        if snapshot.cloud_cover_low_pct >= 60.0
        else _STANDARD_LAPSE_RATE_C_PER_M
    )
    dz = target_z - snapshot.model_elevation_m
    return round(snapshot.temperature_2m_c - dz * lapse, 1)


def estimate_summit_wind_kmh(hill: Hill, snapshot: WeatherSnapshot) -> float:
    """Estimate exposed summit wind speed in km/h.

    Blends upper-air pressure-level winds (925/850 hPa) or 80m model winds with
    summit height above the model terrain to reflect mountain ridge exposure.

    Args:
        hill: Target ``Hill``.
        snapshot: Forecast snapshot for the hill's grid cell.

    Returns:
        Estimated summit wind speed in km/h rounded to 1 decimal place.
    """
    # Check if pressure levels give an upper-air wind near summit altitude.
    wind_profile: list[tuple[float, float]] = [
        (snapshot.model_elevation_m + 10.0, snapshot.wind_speed_10m_kmh)
    ]
    if snapshot.wind_speed_80m_kmh is not None:
        wind_profile.append((snapshot.model_elevation_m + 80.0, snapshot.wind_speed_80m_kmh))
    for level in sorted(snapshot.pressure_levels, key=lambda s: s.altitude_m):
        if level.wind_speed_kmh is not None and level.altitude_m > wind_profile[-1][0] + 20.0:
            wind_profile.append((level.altitude_m, level.wind_speed_kmh))

    target_z = float(hill.elevation_m)
    if len(wind_profile) >= 2:
        if target_z <= wind_profile[0][0]:
            return round(wind_profile[0][1], 1)
        for (z1, w1), (z2, w2) in zip(wind_profile, wind_profile[1:], strict=False):
            if z1 <= target_z <= z2 and z2 > z1:
                ratio = (target_z - z1) / (z2 - z1)
                return round(w1 + ratio * (w2 - w1), 1)
        return round(wind_profile[-1][1], 1)

    # Fallback exposure boost when only 10m wind is present.
    height_gain = max(0.0, target_z - snapshot.model_elevation_m)
    exposure_multiplier = 1.0 + min(0.65, height_gain / 1200.0)
    return round(snapshot.wind_speed_10m_kmh * exposure_multiplier, 1)


def calculate_wind_chill_c(temp_c: float, wind_kmh: float) -> float:
    """Calculate feels-like wind chill temperature using the standard formula.

    Formula is defined for temperatures <= 10 °C and winds >= 4.8 km/h; outside
    that regime returns the air temperature unchanged.

    Args:
        temp_c: Air temperature in degrees Celsius.
        wind_kmh: Wind speed in km/h.

    Returns:
        Wind chill temperature rounded to 1 decimal place.
    """
    if temp_c > 10.0 or wind_kmh < 4.8:
        return round(temp_c, 1)
    v_pow = wind_kmh**0.16
    chill = 13.12 + 0.6215 * temp_c - 11.37 * v_pow + 0.3965 * temp_c * v_pow
    return round(chill, 1)


def describe_wind_advisory(wind_kmh: float) -> str:
    """Translate summit wind speed (km/h) into a concise UK hill advisory.

    Args:
        wind_kmh: Estimated summit wind speed in km/h.

    Returns:
        Human-readable wind hazard label.
    """
    if wind_kmh < 15.0:
        return "Calm / ideal summit conditions"
    if wind_kmh < 30.0:
        return "Light–moderate breeze"
    if wind_kmh < 45.0:
        return "Fresh wind on exposed tops"
    if wind_kmh < 65.0:
        return "Strong — buffeting on ridges"
    if wind_kmh < 85.0:
        return "Gale — strenuous walking on crests"
    return "Severe gale — seek low-level route"


def _compute_inversion_score(
    hill: Hill,
    snapshot: WeatherSnapshot,
    cloud_base_m: float,
    inversion: InversionMetrics,
) -> int:
    """Score (0-100) the likelihood of a true summit-above-cloud inversion.

    An inversion experience requires:
    1. A cloud/mist layer actually present below (`cloud_cover_low_pct >= 35%`).
    2. Minimal rain and no thick mid-level overcast blanketing the sky above.
    3. A stable/inverted upper-air lid with drier air aloft, ideally under high
       atmospheric pressure and light winds.
    4. The hill's summit rising high enough to poke above the valley cloud deck.

    Args:
        hill: Target ``Hill``.
        snapshot: Current forecast snapshot.
        cloud_base_m: Estimated LCL cloud base altitude (m ASL).
        inversion: Upper-air ``InversionMetrics`` diagnostic.

    Returns:
        Integer score between 0 and 100.
    """
    # Without meaningful low cloud there is no cloud sea below the summit.
    if snapshot.cloud_cover_low_pct < 35.0:
        return 0
    # Active frontal rain, snowfall, or dense mid-level overcast kills inversion vistas.
    if (
        snapshot.precipitation_mm >= 0.4
        or snapshot.snowfall_cm >= 0.1
        or snapshot.cloud_cover_mid_pct >= 70.0
    ):
        return 0
    # A summit well below the cloud base cannot poke above the cloud deck.
    if hill.elevation_m < cloud_base_m + 50.0:
        return 0

    score = 0.0

    # 1. Upper-air thermal inversion signal (up to 38 pts).
    if inversion.has_thermal_inversion:
        if inversion.strength_c >= 2.0:
            score += 38.0
        elif inversion.strength_c >= 0.5:
            score += 28.0
        else:
            score += 16.0

    # 2. Drier air aloft above the boundary layer (up to 24 pts).
    if inversion.upper_air_rh_pct is not None:
        if inversion.upper_air_rh_pct <= 45.0:
            score += 24.0
        elif inversion.upper_air_rh_pct <= 65.0:
            score += 15.0
        elif inversion.upper_air_rh_pct <= 78.0:
            score += 6.0
    elif snapshot.cloud_cover_mid_pct < 20.0 and snapshot.cloud_cover_high_pct < 35.0:
        score += 10.0

    # 3. Anticyclonic high pressure (up to 16 pts).
    if snapshot.pressure_msl_hpa >= 1028.0:
        score += 16.0
    elif snapshot.pressure_msl_hpa >= 1020.0:
        score += 11.0
    elif snapshot.pressure_msl_hpa >= 1015.0:
        score += 5.0

    # 4. Light winds prevent turbulent mixing of the inversion lid (up to 12 pts).
    if snapshot.wind_speed_10m_kmh <= 15.0:
        score += 12.0
    elif snapshot.wind_speed_10m_kmh <= 25.0:
        score += 7.0

    # 5. Summit clearance above the cloud base / inversion lid (up to 15 pts).
    clearance_above_base = hill.elevation_m - cloud_base_m
    if clearance_above_base >= 250.0:
        score += 15.0
    elif clearance_above_base >= 120.0:
        score += 10.0
    else:
        score += 4.0

    # Penalise if the summit sits well below the detected inversion lid altitude
    # (meaning it is likely still trapped *inside* the valley fog layer!).
    if inversion.lid_altitude_m is not None and hill.elevation_m < inversion.lid_altitude_m - 80.0:
        score *= 0.45

    return max(0, min(100, round(score)))


def analyze_hill(
    hill: Hill,
    snapshot: WeatherSnapshot,
    origin: Coordinates | None = None,
) -> HillClagAssessment:
    """Evaluate clag, cloud-base margin, and inversion potential for one hill.

    Args:
        hill: Target ``Hill`` to evaluate.
        snapshot: Forecast ``WeatherSnapshot`` for the chosen timestamp.
        origin: Optional starting location to compute estimated drive minutes.

    Returns:
        A populated ``HillClagAssessment`` ready for map rendering and sorting.
    """
    cloud_base_f = estimate_cloud_base_m(snapshot)
    cloud_base_m = round(cloud_base_f)
    cloud_margin_m = cloud_base_m - hill.elevation_m

    inversion = detect_thermal_inversion(snapshot)
    inversion_score = _compute_inversion_score(hill, snapshot, cloud_base_f, inversion)

    summit_temp = estimate_summit_temperature_c(hill, snapshot)
    summit_wind = estimate_summit_wind_kmh(hill, snapshot)
    summit_chill = calculate_wind_chill_c(summit_temp, summit_wind)
    wind_dir = cardinal_direction(snapshot.wind_direction_10m_deg)
    wind_advisory = describe_wind_advisory(summit_wind)

    # Estimate freezing level if Open-Meteo didn't supply one.
    freezing_m: int | None
    if snapshot.freezing_level_m is not None:
        freezing_m = round(snapshot.freezing_level_m)
    elif summit_temp <= 0.0:
        freezing_m = max(0, round(hill.elevation_m + (summit_temp / _STANDARD_LAPSE_RATE_C_PER_M)))
    else:
        freezing_m = round(hill.elevation_m + (summit_temp / _STANDARD_LAPSE_RATE_C_PER_M))

    # Inspect direct summit-level cloud, fog, and winter precipitation signals.
    weather_label = describe_weather_code(snapshot.weather_code)
    is_snowing = (
        snapshot.snowfall_cm >= 0.1
        or snapshot.weather_code in _WMO_SNOW_CODES
        or (snapshot.precipitation_mm >= 0.2 and summit_temp <= 1.0)
    )
    is_foggy = snapshot.weather_code in _WMO_FOG_CODES or (
        snapshot.visibility_m is not None and snapshot.visibility_m <= 2500.0
    )
    is_raining = (
        snapshot.precipitation_mm >= 0.5 or snapshot.weather_code in _WMO_RAIN_CODES
    )
    summit_rh, summit_cloud = _estimate_summit_rh_and_cloud(hill, snapshot)
    summit_saturated = (summit_rh is not None and summit_rh >= 90.0) or (
        summit_cloud is not None and summit_cloud >= 70.0
    )

    # Classify hill into one of the four actionable UK visibility bands.
    # Note: valley fog (`is_foggy`) is expected *below* an inversion summit, so
    # it does not disqualify a high summit sitting above the inversion lid.
    if (
        inversion_score >= 60
        and hill.elevation_m >= cloud_base_m + 60
        and snapshot.cloud_cover_low_pct >= 40.0
        and not is_snowing
    ):
        status = ClagStatus.INVERSION
        explanation = (
            f"Prime inversion candidate ({inversion_score}%): low cloud (~{cloud_base_m}m) "
            f"trapped under {snapshot.pressure_msl_hpa:.0f} hPa high pressure with warmer, "
            f"drier air aloft — summit at {hill.elevation_m}m may break above the cloud sea."
        )
        base_view_score = 78.0 + (inversion_score - 60) * 0.55

    elif is_snowing:
        status = ClagStatus.CLAG
        snow_desc = (
            f"{snapshot.snowfall_cm:.1f} cm/h snowfall"
            if snapshot.snowfall_cm >= 0.1
            else (weather_label.lower() or "wintry precipitation")
        )
        explanation = (
            f"Clag & snow: {snow_desc} with cloud base near {cloud_base_m}m and summit "
            f"temp ~{summit_temp:.1f}°C — poor visibility and winter conditions."
        )
        base_view_score = 18.0

    elif is_foggy:
        status = ClagStatus.CLAG
        vis_note = (
            f"visibility ~{snapshot.visibility_m / 1000.0:.1f} km"
            if snapshot.visibility_m is not None
            else (weather_label.lower() or "hill fog")
        )
        explanation = (
            f"Fog / low visibility ({vis_note}) with cloud base near {cloud_base_m}m — "
            "expect clag on the hill."
        )
        base_view_score = 20.0

    elif summit_saturated and (
        snapshot.cloud_cover_low_pct >= 45.0 or snapshot.cloud_cover_mid_pct >= 55.0
    ):
        status = ClagStatus.CLAG
        rh_note = f"{summit_rh:.0f}% RH" if summit_rh is not None else "dense cloud"
        explanation = (
            f"Likely in clag: upper-air profile indicates saturated cloud ({rh_note}) "
            f"at {hill.elevation_m}m with cloud base near {cloud_base_m}m."
        )
        base_view_score = 24.0

    elif (
        snapshot.cloud_cover_low_pct < 25.0
        and snapshot.cloud_cover_mid_pct < 55.0
        and not is_raining
    ):
        status = ClagStatus.CLEAR
        explanation = (
            f"Clear views likely: only {snapshot.cloud_cover_low_pct:.0f}% low cloud "
            f"and cloud base near {cloud_base_m}m."
        )
        base_view_score = 88.0 - snapshot.cloud_cover_low_pct * 0.3

    elif cloud_margin_m >= 120 and not is_raining:
        status = ClagStatus.CLEAR
        explanation = (
            f"Summit ({hill.elevation_m}m) sits ~{cloud_margin_m}m below the estimated "
            f"cloud base ({cloud_base_m}m) — clear beneath the cloud ceiling."
        )
        base_view_score = 76.0 + min(14.0, cloud_margin_m / 40.0)

    elif cloud_margin_m >= -80 or (snapshot.cloud_cover_low_pct < 58.0 and not is_raining):
        status = ClagStatus.BROKEN
        explanation = (
            f"Marginal views: summit ({hill.elevation_m}m) sits close to the "
            f"~{cloud_base_m}m cloud base ({snapshot.cloud_cover_low_pct:.0f}% low cloud) — "
            "expect cloud drifting on and off the top."
        )
        base_view_score = 52.0 + max(-12.0, min(12.0, cloud_margin_m / 15.0))

    else:
        status = ClagStatus.CLAG
        depth_in_cloud = max(0, hill.elevation_m - cloud_base_m)
        explanation = (
            f"Likely in clag: summit ({hill.elevation_m}m) sits ~{depth_in_cloud}m "
            f"above the {cloud_base_m}m cloud base with {snapshot.cloud_cover_low_pct:.0f}% "
            "low cloud — map & compass day."
        )
        base_view_score = max(8.0, 32.0 - depth_in_cloud / 30.0)

    # Adjust overall view/go score for severe summit winds, rain, and snowfall.
    wind_penalty = max(0.0, (summit_wind - 35.0) * 0.45)
    rain_penalty = min(22.0, snapshot.precipitation_mm * 7.0 + snapshot.snowfall_cm * 12.0)
    view_score = max(0, min(100, round(base_view_score - wind_penalty - rain_penalty)))

    drive_mins = estimate_drive_minutes(origin, hill.coords) if origin is not None else None

    return HillClagAssessment(
        hill=hill,
        snapshot=snapshot,
        status=status,
        cloud_base_m=cloud_base_m,
        cloud_margin_m=cloud_margin_m,
        inversion_score=inversion_score,
        view_score=view_score,
        summit_temp_c=summit_temp,
        summit_wind_kmh=summit_wind,
        summit_wind_dir=wind_dir,
        summit_wind_chill_c=summit_chill,
        wind_advisory=wind_advisory,
        freezing_level_m=freezing_m,
        inversion=inversion,
        explanation=explanation,
        weather_label=weather_label,
        drive_minutes=drive_mins,
    )
