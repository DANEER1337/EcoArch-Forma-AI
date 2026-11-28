"""Prepare model prose for display without discarding unsupported claims silently."""
import html
import re
import unicodedata

_FOREIGN_SCRIPTS = re.compile(r"[\u0590-\u08ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_SCIENTIFIC_NAME = re.compile(r"\b([A-Z][a-z]{2,}) [a-z]{2,}(?:-[a-z]+)?\b")
_SERVICE_TOKEN = re.compile(r"<\|[^>]*\|>|\[/?(?:INST|THINK|ANALYSIS)\]|</?(?:think|analysis|reasoning)\b", re.I)
_ALLOWED_LATIN = {
    "EcoArch", "Forma", "OpenRouter", "FastAPI", "Gemma", "Nemotron", "Corten",
    "EPDM", "WPC", "HPL", "HDPE", "PVC", "LED", "UV", "FSC", "RAL", "BIM", "CAD", "GIS",
    "PDF", "JSON", "API", "URL", "RGB", "ABS", "PET",
}
# Language hints only; this is not a plant identification or suitability catalogue.
_BOTANICAL_GENERA = {
    "Acer", "Aesculus", "Amelanchier", "Berberis", "Betula", "Buxus", "Caragana",
    "Catalpa", "Celtis", "Clematis", "Cornus", "Cotoneaster", "Crataegus", "Elaeagnus",
    "Euonymus", "Festuca", "Fraxinus", "Ginkgo", "Gleditsia", "Hemerocallis", "Hosta",
    "Hydrangea", "Iris", "Juniperus", "Larix", "Lavandula", "Ligustrum", "Lonicera",
    "Malus", "Miscanthus", "Picea", "Pinus", "Populus", "Potentilla", "Prunus", "Quercus",
    "Ribes", "Robinia", "Rosa", "Salix", "Salvia", "Sedum", "Sorbus", "Spiraea",
    "Syringa", "Taxus", "Thuja", "Tilia", "Ulmus", "Viburnum", "Vitis",
}
_ENGLISH_PROSE_STARTS = {
    "there", "this", "the", "please", "choose", "formation", "however", "also",
    "what", "where", "when", "which", "that", "these", "those", "here", "more",
    "less", "first", "second", "use", "keep", "consider", "avoid", "after", "before",
    "always", "never", "good", "new", "old", "city", "urban", "visible", "some",
    "other", "another", "sufficient", "suficiente", "ensure", "check", "water",
}
_BOTANICAL_CONTEXT = re.compile(
    r"растени|озеленени|дерев|кустар|многолетни|злак|хвойн|ботаническ|латинск|\bлат\.|"
    r"подойд[её]т|подойдут|можно рассмотреть", re.I,
)


def clean_answer(text: str) -> str:
    text = html.unescape(unicodedata.normalize("NFC", text))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(
        r"<(think|analysis|reasoning)\b[^>]*>.*?</\1\s*>", "", text, flags=re.I | re.S,
    )
    # An unfinished private-thinking block has no reliable public answer after it.
    text = re.sub(r"<(?:think|analysis|reasoning)\b[^>]*>.*\Z", "", text, flags=re.I | re.S)
    text = re.sub(r"<\|(?:begin_of_text|end_of_text|eot_id|endoftext)\|>", "", text, flags=re.I)
    text = re.sub(r"(?m)^\s*\x60{3}[^\n]*$", "", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", text)
    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", text)
    text = re.sub(r"(?<!\w)\x60([^\x60\n]+)\x60(?!\w)", r"\1", text)
    text = "".join(character for character in text
                   if character in "\n\t" or unicodedata.category(character) not in {"Cc", "Cf"})
    text = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", text)
    return text.strip()


def needs_language_repair(text: str) -> bool:
    if not text or "\ufffd" in text or _FOREIGN_SCRIPTS.search(text) or _SERVICE_TOKEN.search(text):
        return True
    if any(unicodedata.category(character) in {"Co", "Cs"} for character in text):
        return True
    if re.search(r"(?m)^\s*\|.*\|\s*$|</?[a-z]{2,}\b[^>]*>", text, flags=re.I):
        return True
    cyrillic = re.findall(r"[А-Яа-яЁё]", text)
    if len(cyrillic) < 3:
        return True
    prose = re.sub(r"https?://\S+", "", text)

    def scientific_name(match: re.Match) -> str:
        genus = match.group(1)
        if genus.casefold() in _ENGLISH_PROSE_STARTS:
            return match.group(0)
        before = prose[max(0, match.start()-100):match.start()]
        after = prose[match.end():match.end()+12].lstrip()[:1]
        botanical_parenthesis = (
            before.rstrip().endswith("(") and after in {"", ")", ",", ";"}
            and genus.endswith(("a", "us", "um", "is", "es", "on"))
        )
        if genus in _BOTANICAL_GENERA or botanical_parenthesis or _BOTANICAL_CONTEXT.search(before):
            return ""
        return match.group(0)

    prose = _SCIENTIFIC_NAME.sub(scientific_name, prose)
    # Product identifiers may contain Latin letters and numbers, e.g. EPDM-60.
    prose = re.sub(r"\b[A-Za-z][A-Za-z0-9./-]*\d[A-Za-z0-9./-]*\b", "", prose)
    return any(
        word not in _ALLOWED_LATIN
        for word in re.findall(r"[A-Za-z]{3,}", prose)
    )


def contains_service_tokens(text: str) -> bool:
    """Do not ask an editor model to turn unresolved internal tags into prose."""
    return bool(_SERVICE_TOKEN.search(text))
