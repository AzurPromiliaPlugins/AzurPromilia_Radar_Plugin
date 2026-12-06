"""Read the plug-in's embedded UTF-8 language resources."""

import os


def language():
    name = os.environ.get("AZUR_PROMILIA_LANGUAGE", "").strip().lower().replace("_", "-")
    if name in {"zh-hant", "zh-tw", "zh-hk", "zh-mo"} or name.startswith("zh-hant-"):
        return "zh-TW"
    base = name.partition("-")[0]
    if base == "zh":
        return "zh-CN"
    return base if base in {"en", "ja", "ko", "th", "id", "vi"} else "en"


def translator(resource, locale):
    if not resource:
        return lambda text: text
    header, *rows = resource.decode("utf-8-sig").splitlines()
    columns = header.split("\t")
    if locale not in columns:
        return lambda text: text
    column = columns.index(locale)
    translations = {}
    for row in rows:
        fields = row.split("\t")
        if column < len(fields) and fields[column]:
            translations[fields[0]] = fields[column]
    return lambda text: translations.get(text, text)
