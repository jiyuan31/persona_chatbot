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

    # Mandarin names for the safety messages (responses_zh.py); the English
    # ones are used where these are missing.
    region_name_zh: str | None = None
    emergency_medical_label_zh: str | None = None
    police_label_zh: str | None = None
    crisis_support_label_zh: str | None = None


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
        region_name_zh="您所在的地区",
        emergency_medical_label_zh="当地急救服务",
        police_label_zh="当地报警电话",
    ),
    # Chosen by the profile's country (backend/user_profile/country.py) or
    # DEPLOYMENT_REGION.
    "US": SafetyResources(
        region_code="US",
        region_name="the United States",
        emergency_medical_label="emergency services",
        emergency_medical_number="911",
        police_label="the police",
        police_number="911",
        crisis_support_label="the 988 Suicide & Crisis Lifeline (call or text)",
        crisis_support_number="988",
        region_name_zh="美国",
        emergency_medical_label_zh="急救服务",
        police_label_zh="警察",
        crisis_support_label_zh="988 自杀与危机生命线（可打电话或发短信）",
    ),
    "SG": SafetyResources(
        region_code="SG",
        region_name="Singapore",
        emergency_medical_label="the SCDF ambulance service",
        emergency_medical_number="995",
        police_label="the police",
        police_number="999",
        crisis_support_label="Samaritans of Singapore (24 hours)",
        crisis_support_number="1767",
        region_name_zh="新加坡",
        emergency_medical_label_zh="新加坡民防部队（SCDF）救护车服务",
        police_label_zh="警察",
        crisis_support_label_zh="新加坡援人协会（Samaritans of Singapore，24 小时）",
    ),
}
