"""What a host can require before someone joins, and what is still missing.

One list per switch, so the join endpoints, the pre-join check and the form
on the join screens can never disagree.
"""

from rest_framework import exceptions

# Medical fields count as answered with any text: "None" is a real answer.
SAFETY_FIELDS = (
    "trekking_experience",
    "fitness_ratings",
    "allergies",
    "medications",
    "medical_notes",
    "emergency_contact",
)
# First name only: plenty of people have a single name.
PERSONAL_FIELDS = ("first_name", "gender", "date_of_birth", "city", "state")
RATING_KEYS = ("strength", "endurance", "altitude")

LABELS = {
    "trekking_experience": "travel experience",
    "fitness_ratings": "fitness ratings",
    "allergies": "allergies",
    "medications": "medications",
    "medical_notes": "medical notes",
    "emergency_contact": "emergency contact",
    "first_name": "name",
    "gender": "gender",
    "date_of_birth": "date of birth",
    "city": "city",
    "state": "state",
}


def _is_missing(user, field: str) -> bool:
    if field == "first_name":
        return not user.first_name.strip()
    value = getattr(user.profile, field)
    if field == "fitness_ratings":
        return any(key not in (value or {}) for key in RATING_KEYS)
    return not str(value or "").strip()


def missing_fields(trek, user) -> list[str]:
    """Profile fields ``user`` must still fill in to join ``trek``."""
    fields = (SAFETY_FIELDS if trek.require_health_info else ()) + (
        PERSONAL_FIELDS if trek.require_personal_info else ()
    )
    if trek.gender_policy != "ANY" and "gender" not in fields:
        fields += ("gender",)
    return [field for field in fields if _is_missing(user, field)]


def gender_blocked(trek, user) -> bool:
    """The trek is women only or men only, and ``user`` says they are neither
    of those. An unset gender is not blocked: it is asked for as missing."""
    gender = user.profile.gender
    return trek.gender_policy != "ANY" and bool(gender) and gender != trek.gender_policy


def check_gender(trek, user) -> None:
    """Refuse someone a women-only or men-only trek is not for."""
    if gender_blocked(trek, user):
        raise exceptions.ValidationError(f"This trip is {trek.get_gender_policy_display().lower()}.")


def check_requirements(trek, user, share_health_info: bool, share_personal_info: bool) -> None:
    """Refuse the join until everything required is agreed to and filled in."""
    check_gender(trek, user)
    if trek.require_health_info and not share_health_info:
        raise exceptions.ValidationError(
            "This host requires your safety details. Agree to share them to join."
        )
    if trek.require_personal_info and not share_personal_info:
        raise exceptions.ValidationError(
            "This host requires your gender and personal details. Agree to share them to join."
        )
    missing = missing_fields(trek, user)
    if missing:
        names = ", ".join(LABELS[field] for field in missing)
        raise exceptions.ValidationError(f"This host needs a few more details first: {names}.")


def personal_details(user) -> dict:
    """What a host sees once someone agreed to share personal details."""
    profile = user.profile
    return {
        "full_name": user.get_full_name(),
        "gender": profile.gender,
        "age": profile.age,
        "city": profile.city,
        "state": profile.state,
    }
