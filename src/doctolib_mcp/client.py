"""Small client for Doctolib's public patient website endpoints."""

from __future__ import annotations

import asyncio
import math
import time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import httpx

DOCTOLIB = "https://www.doctolib.fr"
GEO_API = "https://geo.api.gouv.fr"
PARIS = ZoneInfo("Europe/Paris")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
)


class DoctolibError(RuntimeError):
    """A request failed or Doctolib returned an unexpected answer."""


class DoctolibClient:
    def __init__(self, min_interval: float = 1.0) -> None:
        self._min_interval = min_interval
        self._last_doctolib_request = 0.0
        self._lock = asyncio.Lock()
        self._http = httpx.AsyncClient(
            timeout=20,
            follow_redirects=True,
            headers={
                "Accept": "application/json",
                "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
                "User-Agent": USER_AGENT,
                "Referer": f"{DOCTOLIB}/",
            },
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def suggest(self, query: str) -> dict[str, Any]:
        data = await self._doctolib("POST", "/patient-health-search/api/v1/autocomplete", json={"query": query})
        return data if isinstance(data, dict) else {"results": data}

    async def find_practitioner(self, name: str, city: str | None = None) -> dict[str, Any]:
        data = await self._doctolib(
            "POST",
            "/patient-health-search/api/v1/autocomplete",
            params={"include": "PROFILES"},
            json={"query": name},
        )
        wanted_city = (city or "").casefold().strip()
        results = []
        for profile in data.get("profiles") or []:
            if wanted_city and wanted_city not in (profile.get("city") or "").casefold():
                continue
            link = profile.get("link")
            results.append(
                {
                    "name": " ".join(
                        part.strip()
                        for part in [profile.get("title"), profile.get("firstName"), profile.get("name")]
                        if part and part.strip()
                    ),
                    "speciality": profile.get("speciality"),
                    "city": profile.get("city"),
                    "profile_id": profile.get("profileId"),
                    "profile_slug": profile_slug(link),
                    "profile_url": f"{DOCTOLIB}{link}" if link else None,
                    "type": profile.get("type"),
                }
            )
        return {"query": name, "city": city, "results": results}

    async def search(
        self,
        keyword: str,
        location: str,
        radius_km: float = 10,
        page: int = 0,
        available_within_days: int | None = None,
        telehealth: bool | None = None,
    ) -> dict[str, Any]:
        place = await self._place(location)
        filters: dict[str, Any] = {}
        if available_within_days is not None:
            until = date.today() + timedelta(days=available_within_days)
            filters["availabilitiesBefore"] = f"{until.isoformat()}T00:00:00.000Z"
        if telehealth is not None:
            filters["telehealth"] = telehealth

        body: dict[str, Any] = {
            "keyword": keyword,
            "location": {"viewport": viewport(place["lat"], place["lng"], radius_km)},
        }
        if filters:
            body["filters"] = filters

        data = await self._doctolib(
            "POST",
            "/patient-health-search/api/v1/hcp/search",
            params={"page": page},
            json=body,
        )
        results = []
        for provider in data.get("healthcareProviders", []):
            result = provider_summary(provider, place)
            if result["distance_km"] is None or result["distance_km"] <= radius_km:
                results.append(result)
        results.sort(key=lambda item: item["distance_km"] if item["distance_km"] is not None else 0)
        return {
            "place": place,
            "page": page,
            "total_reported_by_doctolib": data.get("total"),
            "results": results,
        }

    async def practitioner(self, profile_slug: str) -> dict[str, Any]:
        booking = await self._doctolib(
            "GET",
            "/online_booking/api/slot_selection_funnel/v1/info.json",
            params={"profile_slug": profile_slug, "locale": "fr"},
        )
        booking = booking.get("data", booking)
        public: dict[str, Any] = {}
        try:
            public = (await self._doctolib("GET", f"/profiles/{profile_slug}.json")).get("data", {})
        except DoctolibError:
            public = {}
        return practitioner_summary(profile_slug, booking, public)

    async def availability(
        self,
        visit_motive_id: int,
        agenda_ids: list[int],
        practice_id: int | None = None,
        start_date: date | None = None,
        days: int = 14,
        telehealth: bool = False,
    ) -> dict[str, Any]:
        if not agenda_ids:
            raise ValueError("agenda_ids cannot be empty")
        if not 1 <= days <= 45:
            raise ValueError("days must be between 1 and 45")

        first_day = start_date or paris_today()
        end = first_day + timedelta(days=days)
        cursor = first_day
        responses = []
        while cursor < end:
            limit = max(2, min(15, (end - cursor).days))
            params: dict[str, Any] = {
                "visit_motive_ids": visit_motive_id,
                "agenda_ids": "-".join(str(item) for item in agenda_ids),
                "telehealth": str(telehealth).lower(),
                "start_date": cursor.isoformat(),
                "limit": limit,
            }
            if practice_id is not None:
                params["practice_ids"] = practice_id
            responses.append(await self._doctolib("GET", "/availabilities.json", params=params))
            cursor += timedelta(days=limit)
        return availability_summary(responses, first_day, days)

    async def _place(self, location: str) -> dict[str, Any]:
        clean = location.strip()
        params: dict[str, Any] = {"fields": "nom,code,codesPostaux,centre", "format": "json", "limit": 1}
        if clean.isdigit() and len(clean) == 5:
            params["codePostal"] = clean
        else:
            params.update({"nom": clean, "boost": "population"})
        response = await self._http.get(f"{GEO_API}/communes", params=params)
        response.raise_for_status()
        matches = response.json()
        if not matches or not matches[0].get("centre"):
            raise DoctolibError(f"No French town or postcode matches {location!r}")
        commune = matches[0]
        lng, lat = commune["centre"]["coordinates"]
        return {
            "name": commune.get("nom"),
            "insee_code": commune.get("code"),
            "postcodes": commune.get("codesPostaux", []),
            "lat": lat,
            "lng": lng,
        }

    async def _doctolib(self, method: str, path: str, **kwargs: Any) -> Any:
        async with self._lock:
            wait = self._min_interval - (time.monotonic() - self._last_doctolib_request)
            if wait > 0:
                await asyncio.sleep(wait)
            response = await self._http.request(method, f"{DOCTOLIB}{path}", **kwargs)
            self._last_doctolib_request = time.monotonic()

        if response.status_code in {403, 429}:
            raise DoctolibError(f"Doctolib blocked the request with HTTP {response.status_code}")
        if response.status_code == 410:
            raise DoctolibError("This Doctolib profile no longer accepts online booking")
        if response.status_code not in {200, 206}:
            raise DoctolibError(f"Doctolib returned HTTP {response.status_code}")
        if "json" not in response.headers.get("content-type", ""):
            raise DoctolibError("Doctolib returned a page instead of JSON")
        return response.json()


def paris_today() -> date:
    return datetime.now(PARIS).date()


def availability_summary(responses: list[dict[str, Any]], first_day: date, days: int) -> dict[str, Any]:
    last_day = first_day + timedelta(days=days - 1)
    slots: dict[str, dict[str, Any]] = {}
    request_slots: set[str] = set()
    for response in responses:
        for day in response.get("availabilities", []):
            for slot in day.get("slots", []):
                slot_day = _slot_day(slot)
                if slot_day is not None and first_day <= slot_day <= last_day:
                    slots.setdefault(slot, _slot(slot))
            for slot in day.get("appointment_request_slots") or []:
                slot_day = _slot_day(slot)
                if slot_day is not None and first_day <= slot_day <= last_day:
                    request_slots.add(slot)
            for practitioner, details in (day.get("substitution") or {}).items():
                for slot in (details or {}).get("slots", []):
                    if slot in slots:
                        slots[slot]["practitioner"] = practitioner
                        slots[slot]["practitioner_status"] = details.get("status")

    ordered = sorted(slots.values(), key=lambda item: item["start"])
    by_day: dict[str, list[dict[str, Any]]] = {}
    for slot in ordered:
        by_day.setdefault(slot["date"], []).append(slot)
    later_slot = next((item.get("next_slot") for item in responses if item.get("next_slot")), None)
    reason = next((item.get("reason") for item in responses if item.get("reason")), None)
    return {
        "timezone": "Europe/Paris",
        "start_date": first_day.isoformat(),
        "end_date": last_day.isoformat(),
        "days": days,
        "slot_count": len(ordered),
        "first_slot": ordered[0] if ordered else None,
        "days_with_slots": [{"date": day, "slots": items} for day, items in by_day.items()],
        "appointment_request_slots": sorted(request_slots),
        "next_slot_after_range": None if ordered else later_slot,
        "reason": reason,
        "checked_at": datetime.now(PARIS).isoformat(timespec="seconds"),
    }


def _slot_day(value: str) -> date | None:
    try:
        return datetime.fromisoformat(value).astimezone(PARIS).date()
    except ValueError:
        return None


def _slot(value: str) -> dict[str, Any]:
    local = datetime.fromisoformat(value).astimezone(PARIS)
    return {"start": value, "date": local.date().isoformat(), "time": local.strftime("%H:%M")}


def viewport(lat: float, lng: float, radius_km: float) -> dict[str, dict[str, float]]:
    lat_delta = radius_km / 111.32
    lng_delta = radius_km / (111.32 * max(math.cos(math.radians(lat)), 0.01))
    return {
        "northeast": {"lat": lat + lat_delta, "lng": lng + lng_delta},
        "southwest": {"lat": lat - lat_delta, "lng": lng - lng_delta},
    }


def distance_km(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    d_lat = math.radians(b_lat - a_lat)
    d_lng = math.radians(b_lng - a_lng)
    value = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(a_lat)) * math.cos(math.radians(b_lat)) * math.sin(d_lng / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(value))


def provider_summary(provider: dict[str, Any], place: dict[str, Any]) -> dict[str, Any]:
    location = provider.get("location") or {}
    references = provider.get("references") or {}
    motive = provider.get("matchedVisitMotive") or {}
    online = provider.get("onlineBooking") or {}
    link = provider.get("link")
    distance = None
    if location.get("lat") is not None and location.get("lng") is not None:
        distance = round(distance_km(place["lat"], place["lng"], location["lat"], location["lng"]), 1)
    name = " ".join(part for part in [provider.get("title"), provider.get("firstName"), provider.get("name")] if part)
    return {
        "name": name or provider.get("name"),
        "speciality": (provider.get("speciality") or {}).get("name"),
        "profile_slug": profile_slug(link),
        "profile_url": f"{DOCTOLIB}{link}" if link else None,
        "address": location.get("address"),
        "zipcode": location.get("zipcode"),
        "city": location.get("city"),
        "distance_km": distance,
        "online_booking": "onlineBooking" in (provider.get("services") or []),
        "practice_id": references.get("practiceId"),
        "suggested_visit_motive": {
            "visit_motive_id": motive.get("visitMotiveId"),
            "name": motive.get("name"),
            "agenda_ids": online.get("agendaIds") or motive.get("agendaIds") or [],
            "allows_new_patients": motive.get("allowNewPatients"),
        },
        "languages": provider.get("languages") or [],
        "regulation_sector": provider.get("regulationSector"),
    }


def practitioner_summary(profile_slug: str, booking: dict[str, Any], public: dict[str, Any]) -> dict[str, Any]:
    motives = {motive["id"]: motive for motive in booking.get("visit_motives", [])}
    public_profile = public.get("profile") or {}
    fees_by_practice: dict[int, list[dict[str, Any]]] = {}
    for fee in public.get("fees") or []:
        fees_by_practice.setdefault(int(fee.get("practice_id")), []).append(fee_summary(fee))
    details_by_practice = {
        int(item["practice_id"]): item for item in public.get("details") or [] if item.get("practice_id")
    }
    public_places: dict[int, dict[str, Any]] = {}
    for place in public.get("places") or []:
        for practice_id in place.get("practice_ids") or []:
            public_places[int(practice_id)] = place

    practices: dict[int, dict[str, Any]] = {}
    for place in booking.get("places", []):
        for practice_id in place.get("practice_ids", []):
            practices[int(practice_id)] = {
                "practice_id": int(practice_id),
                "name": place.get("name"),
                "address": place.get("address"),
                "zipcode": place.get("zipcode"),
                "city": place.get("city"),
                "phone": place.get("landline_number"),
                "motives": {},
            }

    for agenda in booking.get("agendas", []):
        if agenda.get("booking_disabled") or agenda.get("booking_temporary_disabled"):
            continue
        for raw_practice_id, motive_ids in (agenda.get("visit_motive_ids_by_practice_id") or {}).items():
            practice_id = int(raw_practice_id)
            practice = practices.setdefault(practice_id, {"practice_id": practice_id, "motives": {}})
            for motive_id in motive_ids:
                motive = motives.get(motive_id, {"id": motive_id})
                entry = practice["motives"].setdefault(
                    motive_id,
                    {
                        "visit_motive_id": motive_id,
                        "name": motive.get("name"),
                        "telehealth": motive.get("telehealth"),
                        "agenda_ids": [],
                        "new_patient_restricted_agenda_ids": restricted_agendas(motive),
                        "matching_fees": matching_fees(motive.get("name"), fees_by_practice.get(practice_id, [])),
                    },
                )
                entry["agenda_ids"].append(agenda["id"])

    result_practices = []
    for practice_id, practice in practices.items():
        item = dict(practice)
        item["visit_motives"] = list(item.pop("motives").values())
        item["fees"] = fees_by_practice.get(practice_id, [])
        item["billing"] = billing_summary(details_by_practice.get(practice_id, {}))
        place = public_places.get(practice_id, {})
        item["opening_hours"] = place.get("opening_hours") or []
        item["access"] = place.get("access_informations") or []
        result_practices.append(item)

    booking_profile = booking.get("profile", {})
    return {
        "profile_slug": profile_slug,
        "profile_id": booking_profile.get("id"),
        "name": booking_profile.get("name_with_title") or booking_profile.get("name"),
        "speciality": (booking_profile.get("speciality") or {}).get("name"),
        "bio": public_profile.get("bio") or None,
        "languages": [item.get("iso_code") for item in public_profile.get("languages") or [] if item.get("iso_code")],
        "practices": result_practices,
        "not_available_from_doctolib_api": [
            "sick-leave policy",
            "CPAM transmission of sick-leave certificates",
            "reimbursement form handling",
            "required consents",
        ],
    }


def fee_summary(fee: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": fee.get("name"),
        "min_eur": _money(fee.get("min_price")),
        "max_eur": _money(fee.get("max_price")),
        "fixed": fee.get("is_fixed"),
    }


def matching_fees(motive_name: str | None, fees: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not motive_name:
        return []
    wanted = _normalized_name(motive_name)
    return [fee for fee in fees if _normalized_name(fee.get("name") or "") == wanted]


def billing_summary(details: dict[str, Any]) -> dict[str, Any]:
    payment_means = details.get("payment_means") or {}
    return {
        "regulation_sector": details.get("regulation_sector"),
        "regulation_sector_details": details.get("regulation_sector_wording"),
        "carte_vitale": details.get("insurance_card"),
        "third_party_payer": details.get("third_party_payer"),
        "payment_methods": [name for name, accepted in payment_means.items() if accepted],
    }


def _money(value: object) -> float | None:
    if value in (None, ""):
        return None
    return float(value)


def _normalized_name(value: str) -> str:
    return " ".join("".join(char.casefold() if char.isalnum() else " " for char in value).split())


def profile_slug(link: str | None) -> str | None:
    if not link:
        return None
    return link.split("?", 1)[0].strip("/").rsplit("/", 1)[-1] or None


def restricted_agendas(motive: dict[str, Any]) -> list[int]:
    result = []
    for restriction in motive.get("new_patient_restrictions") or []:
        result.extend(restriction.get("agenda_ids") or [])
    return sorted(set(result))


def booking_url(profile_url: str, practice_id: int, visit_motive_id: int, telehealth: bool = False) -> str:
    base = profile_url.split("?", 1)[0].rstrip("/")
    query = urlencode(
        {"pid": f"practice-{practice_id}", "telehealth": str(telehealth).lower(), "vmids[]": visit_motive_id},
        quote_via=quote,
    )
    return f"{base}/booking?{query}"
