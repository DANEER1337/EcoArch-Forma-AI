import base64
import binascii
import re
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from answer_quality import clean_answer
from image_validation import is_bench_study_jpeg, prepare_analysis_jpeg
from journal import SurveyRecord

ROOT = Path(__file__).resolve().parent
LOCAL_TIME = timezone(timedelta(hours=5))
PAGE_WIDTH, PAGE_HEIGHT = A4
CONTENT_WIDTH = PAGE_WIDTH - 36 * mm
INK = colors.HexColor("#26251F")
MUTED = colors.HexColor("#605E56")
RULE = colors.HexColor("#D6D0C3")
PAPER = colors.HexColor("#F6F3EB")
CATEGORIES = (
    "Доступность маршрута",
    "Покрытие и отвод воды",
    "Тень и места отдыха",
    "Озеленение и полив",
    "Малые архитектурные формы",
)
CONTEXT_FIELDS = ("title", "city", "sun", "details", "question", "photo")
STUDY_HEADING = "Учебный разбор иллюстрации"
ANALYSIS_HEADINGS = {
    "Что видно", "Проблемы и потенциал", "Предложения",
    "Что проверить на месте", "Что проверить",
}
FONT_FILES = {
    "EcoArch": "DejaVuSans.ttf",
    "EcoArch-Bold": "DejaVuSans-Bold.ttf",
}
for font_name, font_file in FONT_FILES.items():
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font_name, ROOT / "assets" / "fonts" / font_file))


def _text(value) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value or ""))


def _paragraph(value, style) -> Paragraph:
    text = escape(_text(value)).replace("\r\n", "\n").replace("\r", "\n")
    return Paragraph(text.replace("\n", "<br/>"), style)


def _date(milliseconds: int) -> str:
    if not milliseconds:
        return "Дата не указана"
    try:
        return datetime.fromtimestamp(milliseconds / 1000, tz=LOCAL_TIME).strftime("%d.%m.%Y %H:%M")
    except (OverflowError, OSError, ValueError):
        return "Дата не указана"


def _styles():
    base = dict(fontName="EcoArch", textColor=INK, splitLongWords=True)
    return {
        "title": ParagraphStyle("Title", fontName="EcoArch-Bold", fontSize=21, leading=26, spaceAfter=7, textColor=INK),
        "heading": ParagraphStyle(
            "Heading", fontName="EcoArch-Bold", fontSize=12, leading=16,
            spaceBefore=11, spaceAfter=5, keepWithNext=True, textColor=INK,
        ),
        "analysis_heading": ParagraphStyle(
            "AnalysisHeading", fontName="EcoArch-Bold", fontSize=10, leading=14,
            spaceBefore=6, spaceAfter=4, keepWithNext=True, textColor=INK,
        ),
        "body": ParagraphStyle("Body", fontSize=10, leading=15, spaceAfter=7, **base),
        "small": ParagraphStyle(
            "Small", fontName="EcoArch", fontSize=8, leading=11,
            textColor=MUTED, spaceAfter=5,
        ),
        "cell": ParagraphStyle("Cell", fontSize=9, leading=13, alignment=TA_LEFT, **base),
        "cell_header": ParagraphStyle("CellHeader", fontName="EcoArch-Bold", fontSize=9, leading=13, textColor=INK),
    }


def _add_text(story, value, style):
    if not _text(value).strip():
        return
    for block in re.split(r"\n\s*\n", _text(value)):
        story.append(_paragraph(block, style))


def _add_analysis_text(story, value, styles, study=False):
    if study:
        value = value.removeprefix(STUDY_HEADING + "\n\n")
    lines = []

    def flush():
        if lines:
            story.append(_paragraph("\n".join(lines), styles["body"]))
            lines.clear()

    for line in _text(clean_answer(value)).splitlines():
        heading = line.strip().removesuffix(":")
        if heading in ANALYSIS_HEADINGS:
            flush()
            story.append(_paragraph(heading, styles["analysis_heading"]))
        elif not line.strip():
            flush()
        else:
            lines.append(line)
    flush()


def _photo_block(photo, styles, caption, max_height, max_width=CONTENT_WIDTH):
    try:
        image_bytes = base64.b64decode(photo.partition(",")[2], validate=True)
        if is_bench_study_jpeg(image_bytes):
            caption = "Учебная иллюстрация"
        # The same orientation-aware conversion as the AI uses also removes embedded GPS metadata.
        image = Image(BytesIO(prepare_analysis_jpeg(image_bytes)))
        scale = min(max_width / image.imageWidth, max_height / image.imageHeight, 1)
        image.drawWidth, image.drawHeight = image.imageWidth * scale, image.imageHeight * scale
        image.hAlign = "LEFT"
        return [image, Spacer(1, 3), _paragraph(caption, styles["small"])]
    except (binascii.Error, ValueError, OSError):
        return [_paragraph("Фото не удалось включить в отчёт. Загрузите снимок заново.", styles["small"])]


def _add_context(story, context, styles, include_question=True):
    location = []
    if context.city:
        location.append(context.city)
    if context.sun:
        location.append("Освещённость: " + context.sun)
    if location:
        story.append(_paragraph("  ·  ".join(location), styles["body"]))
    if context.details:
        story.append(_paragraph("Условия и задача", styles["heading"]))
        _add_text(story, context.details, styles["body"])
    if include_question and context.question:
        story.append(_paragraph("Вопрос к ассистенту", styles["heading"]))
        _add_text(story, context.question, styles["body"])


def _add_site(story, record, styles):
    details = []
    _add_context(details, record, styles, include_question=False)
    if not record.photo:
        story.extend(details)
        return
    photo_width = CONTENT_WIDTH * 0.54
    photo = _photo_block(record.photo, styles, "Фотография участка", 68 * mm, photo_width)
    overview = Table([[photo, details]], colWidths=[photo_width, CONTENT_WIDTH - photo_width], hAlign="LEFT")
    overview.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("LEFTPADDING", (1, 0), (1, 0), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(Spacer(1, 6))
    if details and overview.wrap(CONTENT_WIDTH, PAGE_HEIGHT)[1] <= 80 * mm:
        story.append(overview)
    else:
        # Single paragraphs and pasted multi-line notes can span more than one page.
        story.extend(details)
        story.append(KeepTogether(photo))


def _is_study_analysis(photo, text):
    if text.startswith(STUDY_HEADING + "\n\n"):
        return True
    return bool(photo) and is_bench_study_jpeg(base64.b64decode(photo.partition(",")[2], validate=True))


def _add_analysis(story, entry, styles, heading, record, historical=False, study=False):
    if heading:
        story.append(CondPageBreak(52 * mm))
        story.append(_paragraph(heading, styles["heading"]))
    metadata = ["Дата разбора " + _date(entry.savedAt)]
    if entry.model:
        metadata.append("Модель " + entry.model)
    if entry.editorModel:
        metadata.append("Редактура текста " + entry.editorModel)
    story.append(_paragraph("  ·  ".join(metadata), styles["small"]))
    changed = any(
        getattr(record, field) != getattr(entry, field) for field in CONTEXT_FIELDS
    )
    if changed and not historical:
        story.append(_paragraph(
            "Этот разбор относится к предыдущей версии карточки. Ниже указаны исходные данные.",
            styles["small"],
        ))
    if historical or changed:
        if entry.title:
            story.append(_paragraph(entry.title, styles["body"]))
        _add_context(story, entry, styles)
        if entry.photo != record.photo:
            if entry.photo:
                photo = _photo_block(entry.photo, styles, "Снимок, использованный в этом разборе.", 56 * mm)
                story.append(KeepTogether(photo))
            else:
                story.append(_paragraph("Снимок этого разбора не сохранён.", styles["small"]))
        elif entry.photo:
            source = "учебная иллюстрация" if study else "фотография"
            story.append(_paragraph(f"Для разбора использована {source} из карточки участка.", styles["small"]))
    elif entry.question:
        story.append(_paragraph("Исходный вопрос", styles["heading"]))
        _add_text(story, entry.question, styles["body"])
    _add_analysis_text(story, entry.text, styles, study)
    if entry.followups:
        story.append(_paragraph("Уточнения по этому разбору", styles["heading"]))
        for reply in entry.followups:
            story.append(_paragraph(reply.question, styles["heading"]))
            _add_analysis_text(story, reply.text, styles)


def _page_footer(canvas, document):
    canvas.saveState()
    canvas.setStrokeColor(RULE)
    canvas.setFont("EcoArch-Bold", 9)
    canvas.setFillColor(INK)
    canvas.drawString(18 * mm, PAGE_HEIGHT - 13 * mm, "EcoArch Assistant")
    canvas.setFont("EcoArch", 8)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(PAGE_WIDTH - 18 * mm, PAGE_HEIGHT - 13 * mm, "Отчёт обследования городской среды")
    canvas.line(18 * mm, PAGE_HEIGHT - 16 * mm, PAGE_WIDTH - 18 * mm, PAGE_HEIGHT - 16 * mm)
    canvas.line(18 * mm, 15 * mm, PAGE_WIDTH - 18 * mm, 15 * mm)
    site = re.sub(r"\s+", " ", document.title).strip()
    if pdfmetrics.stringWidth(site, "EcoArch", 8) > CONTENT_WIDTH - 30 * mm:
        while pdfmetrics.stringWidth(site + "…", "EcoArch", 8) > CONTENT_WIDTH - 30 * mm:
            site = site[:-1]
        site += "…"
    canvas.drawString(18 * mm, 10 * mm, site)
    canvas.drawRightString(PAGE_WIDTH - 18 * mm, 10 * mm, f"Стр. {document.page}")
    canvas.restoreState()


def _add_field_review(story, record, styles):
    statuses = [status.strip() or "Не проверено" for status in record.checks]
    statuses.extend(["Не проверено"] * (len(CATEGORIES) - len(statuses)))
    issues = statuses.count("Есть проблема")
    reviewed = statuses.count("В порядке") + issues
    story.append(CondPageBreak(52 * mm))
    story.append(_paragraph("Ручная проверка", styles["heading"]))
    summary = f"Проверено на месте: {reviewed} из {len(CATEGORIES)}. Пунктов с замечаниями: {issues}."
    story.append(_paragraph(summary, styles["body"]))
    rows = [[_paragraph(name, styles["cell_header"]) for name in ("Что проверяли", "Оценка на месте")]]
    for category, status in zip(CATEGORIES, statuses):
        status_style = styles["cell_header"] if status == "Есть проблема" else styles["cell"]
        rows.append([_paragraph(category, styles["cell"]), _paragraph(status, status_style)])
    checklist = Table(rows, colWidths=[CONTENT_WIDTH * 0.63, CONTENT_WIDTH * 0.37], hAlign="LEFT", repeatRows=1)
    checklist.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), PAPER),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(checklist)
    story.append(_paragraph("Вывод проектировщика", styles["heading"]))
    _add_text(story, record.notes or "Вывод ещё не записан.", styles["body"])


def _paginate(story):
    """Let a long paragraph start below its heading on the current sheet."""
    result = []
    for index, item in enumerate(story):
        following = story[index + 1] if index + 1 < len(story) else None
        if item.getKeepWithNext() and isinstance(following, Paragraph):
            _, paragraph_height = following.wrap(CONTENT_WIDTH, PAGE_HEIGHT)
            if paragraph_height > 65 * mm:
                _, heading_height = item.wrap(CONTENT_WIDTH, PAGE_HEIGHT)
                required = heading_height + item.getSpaceBefore() + item.getSpaceAfter() + 2 * following.style.leading
                result.append(CondPageBreak(required))
                item.keepWithNext = False
        result.append(item)
    return result


def build_report(record: SurveyRecord) -> bytes:
    styles = _styles()
    title = record.title.strip() or "Обследование без названия"
    generated_at = datetime.now(LOCAL_TIME).strftime("%d.%m.%Y %H:%M")
    date_line = "Сформирован " + generated_at + " UTC+5"
    if record.savedAt and _date(record.savedAt) != generated_at:
        date_line += "  ·  Снимок карточки " + _date(record.savedAt)
    story = [
        _paragraph(title, styles["title"]),
        _paragraph(
            "Статус карточки: " + ("черновик" if record.draft else "завершена пользователем"), styles["small"],
        ),
        _paragraph(date_line, styles["small"]),
    ]
    _add_site(story, record, styles)
    _add_field_review(story, record, styles)

    if record.history or record.result:
        story.append(CondPageBreak(82 * mm))
        latest = record.history[-1] if record.history else None
        study = _is_study_analysis(latest.photo, latest.text) if latest else _is_study_analysis(record.photo, record.result)
        if study:
            heading = STUDY_HEADING
            intro = "ИИ разбирает изображение вымышленного двора. Предложения служат примером для работы на похожем участке."
        else:
            heading = "Разбор фото с ИИ"
            intro = "Предварительное обследование по фотографии. Размеры, уклоны и состояние конструкций специалист проверяет на месте."
        story.append(_paragraph(heading, styles["heading"]))
        story.append(_paragraph(intro, styles["small"]))
        if latest:
            _add_analysis(story, latest, styles, None, record, study=study)
        else:
            if record.question:
                story.append(_paragraph("Исходный вопрос", styles["analysis_heading"]))
                _add_text(story, record.question, styles["body"])
            _add_analysis_text(story, record.result, styles, study)
    else:
        story.append(_paragraph("ИИ-разбор ещё не выполнен.", styles["small"]))

    if len(record.history) > 1:
        story.append(PageBreak())
        story.append(_paragraph("История разборов", styles["title"]))
        for index, entry in enumerate(record.history[:-1], start=1):
            study = _is_study_analysis(entry.photo, entry.text)
            heading = f"Разбор {index}. Учебная иллюстрация" if study else f"Разбор {index}"
            _add_analysis(story, entry, styles, heading, record, historical=True, study=study)
            story.append(Spacer(1, 3 * mm))

    with BytesIO() as output:
        document = SimpleDocTemplate(
            output,
            pagesize=A4,
            # SimpleDocTemplate adds six points of frame padding to each margin.
            rightMargin=18 * mm - 6,
            leftMargin=18 * mm - 6,
            topMargin=21 * mm,
            bottomMargin=19 * mm,
            title=_text(title),
            author="Forma AI",
            pageCompression=1,
        )
        document.build(_paginate(story), onFirstPage=_page_footer, onLaterPages=_page_footer)
        return output.getvalue()
