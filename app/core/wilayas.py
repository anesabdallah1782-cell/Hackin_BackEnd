"""Reference list of Algerian wilayas (code, canonical name, Arabic name).

Wilaya values are normalised to the canonical name on input so that filtering
and the wilaya-level leaderboards stay consistent ("alger", "16", "الجزائر"
and "Algiers" all map to "Algiers"). Extend WILAYAS if new wilayas are added.
"""

import re
import unicodedata

WILAYAS: list[tuple[int, str, str]] = [
    (1, "Adrar", "أدرار"),
    (2, "Chlef", "الشلف"),
    (3, "Laghouat", "الأغواط"),
    (4, "Oum El Bouaghi", "أم البواقي"),
    (5, "Batna", "باتنة"),
    (6, "Béjaïa", "بجاية"),
    (7, "Biskra", "بسكرة"),
    (8, "Béchar", "بشار"),
    (9, "Blida", "البليدة"),
    (10, "Bouira", "البويرة"),
    (11, "Tamanrasset", "تمنراست"),
    (12, "Tébessa", "تبسة"),
    (13, "Tlemcen", "تلمسان"),
    (14, "Tiaret", "تيارت"),
    (15, "Tizi Ouzou", "تيزي وزو"),
    (16, "Algiers", "الجزائر"),
    (17, "Djelfa", "الجلفة"),
    (18, "Jijel", "جيجل"),
    (19, "Sétif", "سطيف"),
    (20, "Saïda", "سعيدة"),
    (21, "Skikda", "سكيكدة"),
    (22, "Sidi Bel Abbès", "سيدي بلعباس"),
    (23, "Annaba", "عنابة"),
    (24, "Guelma", "قالمة"),
    (25, "Constantine", "قسنطينة"),
    (26, "Médéa", "المدية"),
    (27, "Mostaganem", "مستغانم"),
    (28, "M'Sila", "المسيلة"),
    (29, "Mascara", "معسكر"),
    (30, "Ouargla", "ورقلة"),
    (31, "Oran", "وهران"),
    (32, "El Bayadh", "البيض"),
    (33, "Illizi", "إليزي"),
    (34, "Bordj Bou Arréridj", "برج بوعريريج"),
    (35, "Boumerdès", "بومرداس"),
    (36, "El Tarf", "الطارف"),
    (37, "Tindouf", "تندوف"),
    (38, "Tissemsilt", "تيسمسيلت"),
    (39, "El Oued", "الوادي"),
    (40, "Khenchela", "خنشلة"),
    (41, "Souk Ahras", "سوق أهراس"),
    (42, "Tipaza", "تيبازة"),
    (43, "Mila", "ميلة"),
    (44, "Aïn Defla", "عين الدفلى"),
    (45, "Naâma", "النعامة"),
    (46, "Aïn Témouchent", "عين تموشنت"),
    (47, "Ghardaïa", "غرداية"),
    (48, "Relizane", "غليزان"),
    (49, "Timimoun", "تيميمون"),
    (50, "Bordj Badji Mokhtar", "برج باجي مختار"),
    (51, "Ouled Djellal", "أولاد جلال"),
    (52, "Béni Abbès", "بني عباس"),
    (53, "In Salah", "عين صالح"),
    (54, "In Guezzam", "عين قزام"),
    (55, "Touggourt", "تقرت"),
    (56, "Djanet", "جانت"),
    (57, "El M'Ghair", "المغير"),
    (58, "El Meniaa", "المنيعة"),
]

_EXTRA_ALIASES = {"alger": "Algiers", "eldjazair": "Algiers", "wahran": "Oran", "qacentina": "Constantine"}


def _key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^\w]", "", stripped.casefold())


_LOOKUP: dict[str, str] = {}
for _code, _name, _ar in WILAYAS:
    _LOOKUP[_key(_name)] = _name
    _LOOKUP[_key(_ar)] = _name
    _LOOKUP[str(_code)] = _name
    _LOOKUP[f"{_code:02d}"] = _name
for _alias, _name in _EXTRA_ALIASES.items():
    _LOOKUP[_alias] = _name


def normalize_wilaya(value: str) -> str:
    """Return the canonical wilaya name or raise ValueError."""
    canonical = _LOOKUP.get(_key(value.strip()))
    if canonical is None:
        raise ValueError(f"Unknown wilaya: {value!r}")
    return canonical
