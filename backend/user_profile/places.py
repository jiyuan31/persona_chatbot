"""Countries and well-known places, to catch a profile whose country and
city disagree ("United States" with "Kuala Lumpur").

Everything is a local list: the city a user types is marked sensitive and is
never sent to a lookup service. The list only needs the places people are
likely to type; a place it does not know is simply not checked.

Codes are ISO 3166-1 alpha-2, lower case. A place name shared by several
countries maps to all of them ("paris": France and the United States), so it
never causes a false alarm.
"""

import re
import unicodedata
from typing import Any

# U.S. states and D.C. (two-letter postal code, name), for "Which state?"
# beside the city in the profile and for matching local groups
# (community/local.py): "Bethlehem" is in Pennsylvania and in Georgia.
US_STATE_NAMES: tuple[tuple[str, str], ...] = (
    ("al", "Alabama"),
    ("ak", "Alaska"),
    ("az", "Arizona"),
    ("ar", "Arkansas"),
    ("ca", "California"),
    ("co", "Colorado"),
    ("ct", "Connecticut"),
    ("de", "Delaware"),
    ("dc", "District of Columbia"),
    ("fl", "Florida"),
    ("ga", "Georgia"),
    ("hi", "Hawaii"),
    ("id", "Idaho"),
    ("il", "Illinois"),
    ("in", "Indiana"),
    ("ia", "Iowa"),
    ("ks", "Kansas"),
    ("ky", "Kentucky"),
    ("la", "Louisiana"),
    ("me", "Maine"),
    ("md", "Maryland"),
    ("ma", "Massachusetts"),
    ("mi", "Michigan"),
    ("mn", "Minnesota"),
    ("ms", "Mississippi"),
    ("mo", "Missouri"),
    ("mt", "Montana"),
    ("ne", "Nebraska"),
    ("nv", "Nevada"),
    ("nh", "New Hampshire"),
    ("nj", "New Jersey"),
    ("nm", "New Mexico"),
    ("ny", "New York"),
    ("nc", "North Carolina"),
    ("nd", "North Dakota"),
    ("oh", "Ohio"),
    ("ok", "Oklahoma"),
    ("or", "Oregon"),
    ("pa", "Pennsylvania"),
    ("ri", "Rhode Island"),
    ("sc", "South Carolina"),
    ("sd", "South Dakota"),
    ("tn", "Tennessee"),
    ("tx", "Texas"),
    ("ut", "Utah"),
    ("vt", "Vermont"),
    ("va", "Virginia"),
    ("wa", "Washington"),
    ("wv", "West Virginia"),
    ("wi", "Wisconsin"),
    ("wy", "Wyoming"),
)

# (code, name, other names people use)
COUNTRIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("af", "Afghanistan", ()),
    ("al", "Albania", ()),
    ("dz", "Algeria", ()),
    ("ad", "Andorra", ()),
    ("ao", "Angola", ()),
    ("ag", "Antigua and Barbuda", ("antigua",)),
    ("ar", "Argentina", ()),
    ("am", "Armenia", ()),
    ("au", "Australia", ()),
    ("at", "Austria", ()),
    ("az", "Azerbaijan", ()),
    ("bs", "Bahamas", ("the bahamas",)),
    ("bh", "Bahrain", ()),
    ("bd", "Bangladesh", ()),
    ("bb", "Barbados", ()),
    ("by", "Belarus", ()),
    ("be", "Belgium", ()),
    ("bz", "Belize", ()),
    ("bj", "Benin", ()),
    ("bt", "Bhutan", ()),
    ("bo", "Bolivia", ()),
    ("ba", "Bosnia and Herzegovina", ("bosnia",)),
    ("bw", "Botswana", ()),
    ("br", "Brazil", ("brasil",)),
    ("bn", "Brunei", ("brunei darussalam",)),
    ("bg", "Bulgaria", ()),
    ("bf", "Burkina Faso", ()),
    ("bi", "Burundi", ()),
    ("cv", "Cabo Verde", ("cape verde",)),
    ("kh", "Cambodia", ()),
    ("cm", "Cameroon", ()),
    ("ca", "Canada", ()),
    ("cf", "Central African Republic", ()),
    ("td", "Chad", ()),
    ("cl", "Chile", ()),
    ("cn", "China", ("mainland china", "prc", "中国")),
    ("co", "Colombia", ()),
    ("km", "Comoros", ()),
    ("cg", "Congo", ("republic of the congo", "congo brazzaville")),
    ("cd", "Democratic Republic of the Congo", ("dr congo", "drc", "congo kinshasa")),
    ("cr", "Costa Rica", ()),
    ("ci", "Côte d’Ivoire", ("ivory coast", "cote d'ivoire")),
    ("hr", "Croatia", ()),
    ("cu", "Cuba", ()),
    ("cy", "Cyprus", ()),
    ("cz", "Czechia", ("czech republic",)),
    ("dk", "Denmark", ()),
    ("dj", "Djibouti", ()),
    ("dm", "Dominica", ()),
    ("do", "Dominican Republic", ()),
    ("ec", "Ecuador", ()),
    ("eg", "Egypt", ()),
    ("sv", "El Salvador", ()),
    ("gq", "Equatorial Guinea", ()),
    ("er", "Eritrea", ()),
    ("ee", "Estonia", ()),
    ("sz", "Eswatini", ("swaziland",)),
    ("et", "Ethiopia", ()),
    ("fj", "Fiji", ()),
    ("fi", "Finland", ()),
    ("fr", "France", ()),
    ("ga", "Gabon", ()),
    ("gm", "Gambia", ("the gambia",)),
    ("ge", "Georgia", ()),
    ("de", "Germany", ("deutschland",)),
    ("gh", "Ghana", ()),
    ("gr", "Greece", ()),
    ("gd", "Grenada", ()),
    ("gt", "Guatemala", ()),
    ("gn", "Guinea", ()),
    ("gw", "Guinea-Bissau", ()),
    ("gy", "Guyana", ()),
    ("ht", "Haiti", ()),
    ("hn", "Honduras", ()),
    ("hk", "Hong Kong", ("hong kong sar", "香港")),
    ("hu", "Hungary", ()),
    ("is", "Iceland", ()),
    ("in", "India", ()),
    ("id", "Indonesia", ()),
    ("ir", "Iran", ()),
    ("iq", "Iraq", ()),
    ("ie", "Ireland", ("republic of ireland", "eire")),
    ("il", "Israel", ()),
    ("it", "Italy", ("italia",)),
    ("jm", "Jamaica", ()),
    ("jp", "Japan", ("日本",)),
    ("jo", "Jordan", ()),
    ("kz", "Kazakhstan", ()),
    ("ke", "Kenya", ()),
    ("ki", "Kiribati", ()),
    ("kp", "North Korea", ()),
    ("kr", "South Korea", ("korea", "republic of korea", "韩国")),
    ("xk", "Kosovo", ()),
    ("kw", "Kuwait", ()),
    ("kg", "Kyrgyzstan", ()),
    ("la", "Laos", ()),
    ("lv", "Latvia", ()),
    ("lb", "Lebanon", ()),
    ("ls", "Lesotho", ()),
    ("lr", "Liberia", ()),
    ("ly", "Libya", ()),
    ("li", "Liechtenstein", ()),
    ("lt", "Lithuania", ()),
    ("lu", "Luxembourg", ()),
    ("mo", "Macao", ("macau", "澳门")),
    ("mg", "Madagascar", ()),
    ("mw", "Malawi", ()),
    ("my", "Malaysia", ("马来西亚",)),
    ("mv", "Maldives", ()),
    ("ml", "Mali", ()),
    ("mt", "Malta", ()),
    ("mh", "Marshall Islands", ()),
    ("mr", "Mauritania", ()),
    ("mu", "Mauritius", ()),
    ("mx", "Mexico", ("méxico",)),
    ("fm", "Micronesia", ()),
    ("md", "Moldova", ()),
    ("mc", "Monaco", ()),
    ("mn", "Mongolia", ()),
    ("me", "Montenegro", ()),
    ("ma", "Morocco", ()),
    ("mz", "Mozambique", ()),
    ("mm", "Myanmar", ("burma",)),
    ("na", "Namibia", ()),
    ("nr", "Nauru", ()),
    ("np", "Nepal", ()),
    ("nl", "Netherlands", ("holland", "the netherlands")),
    ("nz", "New Zealand", ("aotearoa",)),
    ("ni", "Nicaragua", ()),
    ("ne", "Niger", ()),
    ("ng", "Nigeria", ()),
    ("mk", "North Macedonia", ("macedonia",)),
    ("no", "Norway", ()),
    ("om", "Oman", ()),
    ("pk", "Pakistan", ()),
    ("pw", "Palau", ()),
    ("ps", "Palestine", ()),
    ("pa", "Panama", ()),
    ("pg", "Papua New Guinea", ()),
    ("py", "Paraguay", ()),
    ("pe", "Peru", ()),
    ("ph", "Philippines", ("the philippines",)),
    ("pl", "Poland", ()),
    ("pt", "Portugal", ()),
    ("pr", "Puerto Rico", ()),
    ("qa", "Qatar", ()),
    ("ro", "Romania", ()),
    ("ru", "Russia", ("russian federation",)),
    ("rw", "Rwanda", ()),
    ("kn", "Saint Kitts and Nevis", ()),
    ("lc", "Saint Lucia", ()),
    ("vc", "Saint Vincent and the Grenadines", ()),
    ("ws", "Samoa", ()),
    ("sm", "San Marino", ()),
    ("st", "São Tomé and Príncipe", ("sao tome",)),
    ("sa", "Saudi Arabia", ()),
    ("sn", "Senegal", ()),
    ("rs", "Serbia", ()),
    ("sc", "Seychelles", ()),
    ("sl", "Sierra Leone", ()),
    ("sg", "Singapore", ("新加坡",)),
    ("sk", "Slovakia", ()),
    ("si", "Slovenia", ()),
    ("sb", "Solomon Islands", ()),
    ("so", "Somalia", ()),
    ("za", "South Africa", ()),
    ("ss", "South Sudan", ()),
    ("es", "Spain", ("españa",)),
    ("lk", "Sri Lanka", ()),
    ("sd", "Sudan", ()),
    ("sr", "Suriname", ()),
    ("se", "Sweden", ()),
    ("ch", "Switzerland", ()),
    ("sy", "Syria", ()),
    ("tw", "Taiwan", ("台湾",)),
    ("tj", "Tajikistan", ()),
    ("tz", "Tanzania", ()),
    ("th", "Thailand", ()),
    ("tl", "Timor-Leste", ("east timor",)),
    ("tg", "Togo", ()),
    ("to", "Tonga", ()),
    ("tt", "Trinidad and Tobago", ("trinidad",)),
    ("tn", "Tunisia", ()),
    ("tr", "Türkiye", ("turkey", "turkiye")),
    ("tm", "Turkmenistan", ()),
    ("tv", "Tuvalu", ()),
    ("ug", "Uganda", ()),
    ("ua", "Ukraine", ()),
    ("ae", "United Arab Emirates", ("uae", "emirates")),
    ("gb", "United Kingdom", ("uk", "u k", "great britain", "britain", "england", "scotland", "wales", "northern ireland")),
    ("us", "United States", ("usa", "u s a", "u s", "us", "united states of america", "america", "美国")),
    ("uy", "Uruguay", ()),
    ("uz", "Uzbekistan", ()),
    ("vu", "Vanuatu", ()),
    ("va", "Vatican City", ("holy see", "vatican")),
    ("ve", "Venezuela", ()),
    ("vn", "Vietnam", ("viet nam",)),
    ("ye", "Yemen", ()),
    ("zm", "Zambia", ()),
    ("zw", "Zimbabwe", ()),
)

COUNTRY_NAMES: dict[str, str] = {code: name for code, name, _ in COUNTRIES}

# Places people type as "city or region", with every country each could mean.
PLACES: dict[str, tuple[str, ...]] = {
    # United States: states, and cities whose name is not also a big foreign city.
    **{
        state: ("us",)
        for state in (
            "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
            "connecticut", "delaware", "florida", "hawaii", "idaho", "illinois",
            "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine", "maryland",
            "massachusetts", "michigan", "minnesota", "mississippi", "missouri",
            "montana", "nebraska", "nevada", "new hampshire", "new jersey",
            "new mexico", "new york", "north carolina", "north dakota", "ohio",
            "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina",
            "south dakota", "tennessee", "texas", "utah", "vermont", "virginia",
            "west virginia", "wisconsin", "wyoming", "district of columbia",
            "los angeles", "san francisco", "san diego", "san jose", "seattle",
            "chicago", "houston", "dallas", "austin", "phoenix", "philadelphia",
            "boston", "miami", "atlanta", "denver", "detroit", "minneapolis",
            "pittsburgh", "baltimore", "las vegas", "nashville", "new orleans",
            "orlando", "tampa", "portland", "sacramento", "brooklyn", "manhattan",
            "queens", "bronx", "honolulu", "allentown",
        )
    },
    "washington": ("us",),
    "bethlehem": ("us", "ps"),
    "georgia": ("us", "ge"),
    "washington dc": ("us",),
    # Singapore: areas and towns.
    **{
        area: ("sg",)
        for area in (
            "ang mo kio", "bedok", "bishan", "bukit batok", "bukit merah",
            "bukit panjang", "bukit timah", "choa chu kang", "clementi", "geylang",
            "hougang", "jurong", "jurong east", "jurong west", "kallang", "marine parade",
            "pasir ris", "punggol", "queenstown", "sembawang", "sengkang", "serangoon",
            "tampines", "toa payoh", "woodlands", "yishun", "orchard", "novena",
            "tiong bahru", "changi",
        )
    },
    # Elsewhere: capitals and large cities.
    "kuala lumpur": ("my",), "penang": ("my",), "johor bahru": ("my",), "ipoh": ("my",),
    "jakarta": ("id",), "bali": ("id",), "surabaya": ("id",),
    "bangkok": ("th",), "chiang mai": ("th",), "phuket": ("th",),
    "manila": ("ph",), "cebu": ("ph",), "quezon city": ("ph",),
    "hanoi": ("vn",), "ho chi minh city": ("vn",), "saigon": ("vn",),
    "beijing": ("cn",), "shanghai": ("cn",), "guangzhou": ("cn",), "shenzhen": ("cn",),
    "chengdu": ("cn",), "wuhan": ("cn",), "hangzhou": ("cn",), "nanjing": ("cn",),
    "tianjin": ("cn",), "xiamen": ("cn",), "北京": ("cn",), "上海": ("cn",),
    "taipei": ("tw",), "kaohsiung": ("tw",),
    "tokyo": ("jp",), "osaka": ("jp",), "kyoto": ("jp",), "yokohama": ("jp",),
    "seoul": ("kr",), "busan": ("kr",),
    "mumbai": ("in",), "delhi": ("in",), "new delhi": ("in",), "bangalore": ("in",),
    "bengaluru": ("in",), "chennai": ("in",), "kolkata": ("in",), "hyderabad": ("in", "pk"),
    "karachi": ("pk",), "lahore": ("pk",), "islamabad": ("pk",),
    "dhaka": ("bd",), "colombo": ("lk",), "kathmandu": ("np",),
    "sydney": ("au", "ca"), "melbourne": ("au", "us"), "brisbane": ("au",), "perth": ("au", "gb"),
    "adelaide": ("au",), "canberra": ("au",), "queensland": ("au",), "new south wales": ("au",),
    "victoria": ("au", "ca", "sc"),
    "auckland": ("nz",), "wellington": ("nz",), "christchurch": ("nz",),
    "toronto": ("ca",), "vancouver": ("ca", "us"), "montreal": ("ca",), "ottawa": ("ca",),
    "calgary": ("ca",), "ontario": ("ca", "us"), "quebec": ("ca",), "british columbia": ("ca",),
    "alberta": ("ca",),
    "london": ("gb", "ca"), "manchester": ("gb", "us"), "birmingham": ("gb", "us"),
    "edinburgh": ("gb",), "glasgow": ("gb",), "liverpool": ("gb",), "leeds": ("gb",),
    "cardiff": ("gb",), "belfast": ("gb",), "bristol": ("gb", "us"),
    "dublin": ("ie", "us"), "cork": ("ie",),
    "paris": ("fr", "us"), "lyon": ("fr",), "marseille": ("fr",), "nice": ("fr",),
    "berlin": ("de", "us"), "munich": ("de",), "hamburg": ("de",), "frankfurt": ("de",),
    "cologne": ("de",),
    "amsterdam": ("nl",), "rotterdam": ("nl",), "brussels": ("be",),
    "madrid": ("es",), "barcelona": ("es",), "lisbon": ("pt",), "porto": ("pt",),
    "rome": ("it", "us"), "milan": ("it",), "naples": ("it", "us"), "florence": ("it", "us"),
    "venice": ("it", "us"),
    "vienna": ("at", "us"), "zurich": ("ch",), "geneva": ("ch",),
    "stockholm": ("se",), "oslo": ("no",), "copenhagen": ("dk",), "helsinki": ("fi",),
    "warsaw": ("pl",), "prague": ("cz",), "budapest": ("hu",), "athens": ("gr", "us"),
    "istanbul": ("tr",), "ankara": ("tr",), "moscow": ("ru", "us"),
    "saint petersburg": ("ru", "us"), "kyiv": ("ua",), "kiev": ("ua",),
    "dubai": ("ae",), "abu dhabi": ("ae",), "doha": ("qa",), "riyadh": ("sa",),
    "jeddah": ("sa",), "tel aviv": ("il",), "jerusalem": ("il", "ps"),
    "cairo": ("eg",), "lagos": ("ng",), "nairobi": ("ke",), "johannesburg": ("za",),
    "cape town": ("za",), "accra": ("gh",), "casablanca": ("ma",),
    "mexico city": ("mx",), "guadalajara": ("mx",), "sao paulo": ("br",),
    "rio de janeiro": ("br",), "buenos aires": ("ar",), "santiago": ("cl", "do"),
    "lima": ("pe", "us"), "bogota": ("co",),
}

_SEPARATORS = re.compile(r"[^\w一-鿿]+")


def plain_text(text: str) -> str:
    """Lower case, without accents or punctuation: "Côte d'Ivoire" -> "cote d ivoire"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(_SEPARATORS.sub(" ", without_marks).split())


def _build_index() -> dict[str, set[str]]:
    index: dict[str, set[str]] = {}
    for code, name, aliases in COUNTRIES:
        for label in (name, *aliases):
            index.setdefault(plain_text(label), set()).add(code)
    for place, codes in PLACES.items():
        index.setdefault(plain_text(place), set()).update(codes)
    return index


_INDEX = _build_index()
# Longest names first, so "new south wales" is found before "wales".
_NAMES = sorted(_INDEX, key=len, reverse=True)


def country_code_for(text: Any) -> str | None:
    """The country a value names: a code ("gb"), a name or a common alias."""
    if not isinstance(text, str) or not text.strip():
        return None
    if text.strip().lower() in COUNTRY_NAMES:
        return text.strip().lower()
    for code, name, aliases in COUNTRIES:
        if plain_text(text) in {plain_text(label) for label in (name, *aliases)}:
            return code
    return None


def countries_named_in(text: str) -> set[str]:
    """Every country a free-text place could be in; empty if none is recognised.

    An unknown or misspelled place is not guessed at.
    """
    plain = f" {plain_text(text)} "
    found: set[str] = set()
    for name in _NAMES:
        if f" {name} " in plain:
            found |= _INDEX[name]
            # Do not match "wales" again inside "new south wales".
            plain = plain.replace(f" {name} ", " | ")
    return found


def chosen_country(values: dict[str, Any]) -> str | None:
    """The country code the profile's country answers give, or None if not stated."""
    country = values.get("country")
    if country == "united_states":
        return "us"
    if country == "other":
        return country_code_for(values.get("country_other"))
    return None


def place_mismatch(values: dict[str, Any]) -> tuple[str, str, str] | None:
    """(chosen country, typed place, a country it names) when they disagree.

    Only clear disagreements count: the typed place must name a known place,
    and none of the countries it could be in is the chosen one.
    """
    chosen = chosen_country(values)
    location = values.get("location")
    if chosen is None or not isinstance(location, str) or not location.strip():
        return None
    named = countries_named_in(location)
    if not named or chosen in named:
        return None
    other = sorted(named, key=lambda code: COUNTRY_NAMES.get(code, code))[0]
    return COUNTRY_NAMES[chosen], location.strip(), COUNTRY_NAMES.get(other, other)
