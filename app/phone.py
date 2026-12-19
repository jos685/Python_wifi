import re


def normalize_ke_phone(raw: str) -> str | None:
    digits = re.sub(r"[^\d+]", "", raw.strip()).lstrip("+")
    if digits.startswith("0"):
        digits = "254" + digits[1:]
    elif len(digits) == 9 and digits[0] in "17":
        digits = "254" + digits
    if re.fullmatch(r"254[17]\d{8}", digits):
        return "+" + digits
    return None