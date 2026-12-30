from datetime import date

from doctolib_mcp.client import availability_summary, booking_url, practitioner_summary, profile_slug, viewport


def test_viewport_contains_center() -> None:
    box = viewport(48.8566, 2.3522, 10)

    assert box["southwest"]["lat"] < 48.8566 < box["northeast"]["lat"]
    assert box["southwest"]["lng"] < 2.3522 < box["northeast"]["lng"]


def test_profile_slug_ignores_query() -> None:
    assert profile_slug("/dermatologue/paris/jane-doe?pid=practice-1") == "jane-doe"


def test_booking_url_preselects_practice_and_motive() -> None:
    url = booking_url("https://www.doctolib.fr/dermatologue/paris/jane-doe?pid=x", 12, 34)

    assert url.endswith("/jane-doe/booking?pid=practice-12&telehealth=false&vmids%5B%5D=34")


def test_availability_summary_keeps_only_requested_paris_days() -> None:
    summary = availability_summary(
        [
            {
                "availabilities": [
                    {
                        "date": "2027-01-05",
                        "slots": ["2027-01-05T09:00:00.000+01:00", "2027-01-06T09:00:00.000+01:00"],
                        "substitution": {
                            "Dr Substitute": {"status": "substitute", "slots": ["2027-01-05T09:00:00.000+01:00"]}
                        },
                    }
                ],
                "next_slot": "2027-01-20T09:00:00.000+01:00",
            }
        ],
        date(2027, 1, 5),
        1,
    )

    assert summary["end_date"] == "2027-01-05"
    assert summary["slot_count"] == 1
    assert summary["first_slot"]["practitioner"] == "Dr Substitute"
    assert summary["next_slot_after_range"] is None


def test_practitioner_summary_adds_public_fees_and_billing() -> None:
    booking = {
        "profile": {"id": 1, "name_with_title": "Dr Doctor"},
        "visit_motives": [{"id": 3, "name": "Consultation vidéo - patient suivi", "telehealth": True}],
        "agendas": [{"id": 4, "visit_motive_ids_by_practice_id": {"2": [3]}}],
        "places": [{"practice_ids": [2], "name": "Cabinet"}],
    }
    public = {
        "profile": {"languages": [{"iso_code": "fr"}]},
        "fees": [{"practice_id": 2, "name": "Consultation vidéo - patient suivi", "min_price": "70.0"}],
        "details": [
            {
                "practice_id": 2,
                "insurance_card": True,
                "regulation_sector": "Conventionné secteur 2",
                "payment_means": {"credit_card": True, "cash": False},
            }
        ],
        "places": [{"practice_ids": [2], "opening_hours": [{"day": 1, "ranges": [["09:00", "18:00"]]}]}],
    }

    summary = practitioner_summary("doctor", booking, public)
    practice = summary["practices"][0]

    assert practice["visit_motives"][0]["matching_fees"][0]["min_eur"] == 70.0
    assert practice["billing"]["carte_vitale"] is True
    assert practice["billing"]["payment_methods"] == ["credit_card"]
    assert "sick-leave policy" in summary["not_available_from_doctolib_api"]
