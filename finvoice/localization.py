from unicodedata import category, name, normalize


ENGLISH = "en-IN"
TRANSLATABLE_DETAILS = {
    "issue", "coupon_frequency", "seniority", "early_redemption", "share_class", "custodian", "notes",
}


def uses_latin_script(value):
    return all(
        character.isascii()
        or (category(character)[0] not in "LMN")
        or (category(character).startswith("L") and name(character, "").startswith("LATIN "))
        for character in normalize("NFC", value)
    )


def translatable_text(holding):
    fields = {key: value for key, value in holding.get("details", {}).items()
              if key in TRANSLATABLE_DETAILS and value}
    if not holding.get("instrument") and holding.get("name"):
        fields["name"] = holding["name"]
    return fields
