from dataclasses import dataclass


@dataclass(frozen=True)
class SafetyResources:
    """Regional emergency and support contact information used in safety responses."""
    region_code: str
    region_name: str

    emergency_medical_label: str
    emergency_medical_number: str

    police_label: str
    police_number: str

    crisis_support_label: str | None = None
    crisis_support_number: str | None = None

    medical_advice_label: str | None = None
    medical_advice_number: str | None = None


SAFETY_RESOURCES_BY_REGION: dict[
    str,
    SafetyResources,
] = {
    "default": SafetyResources(
        region_code="default",
        region_name="your area",
        emergency_medical_label="local emergency services",
        emergency_medical_number="",
        police_label="local police emergency service",
        police_number="",
    ),
}
