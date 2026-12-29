"""TXT, DOCX, PDF, SRT, VTT and JSON files made from a transcript."""

from __future__ import annotations

import io
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from . import APP_NAME, models
from .db import Recording, Segment

ASSETS = Path(__file__).parent / "assets"
UNCERTAIN_NOTE = (
    "Mətn avtomatik tanınıb və səhvlər ola bilər. "
    "[?] işarəsi proqramın əmin olmadığı yerləri göstərir."
)
PLAIN_NOTE = "Mətn avtomatik tanınıb və səhvlər ola bilər."


@dataclass
class Options:
    timestamps: bool = False
    mark_uncertain: bool = False


def clock(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _subtitle_clock(seconds: float, separator: str) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{separator}{ms % 1000:03d}"


def _text(segment: Segment, options: Options) -> str:
    text = segment.text.strip()
    if options.mark_uncertain and text and segment.confidence == "uncertain" and not segment.reviewed:
        return f"{text} [?]"
    return text


def _spoken(segments: list[Segment]) -> list[Segment]:
    return [s for s in segments if s.text.strip()]


def paragraphs(segments: list[Segment], options: Options) -> list[str]:
    """Running text without timestamps, split where the transcript has line breaks."""
    parts: list[str] = []
    for segment in segments:
        text = _text(segment, options)
        if text:
            parts.append(text)
        parts.append("\n\n" if "\n" in (segment.tail or "") else " ")
    joined = "".join(parts)
    return [re.sub(r"[ \t]+", " ", p).strip() for p in re.split(r"\n+", joined) if p.strip()]


def details(recording: Recording) -> list[tuple[str, str]]:
    rows = [
        ("Fayl", recording.filename),
        ("Yüklənmə tarixi", recording.created_at.astimezone().strftime("%d.%m.%Y %H:%M")),
        ("Müddət", clock(recording.duration)),
        ("Sözlər", str(recording.word_count)),
    ]
    if recording.model:
        rows.append(("Tanıma modeli", models.display_name(recording.model)))
    return rows


def to_txt(recording: Recording, segments: list[Segment], options: Options) -> bytes:
    if options.timestamps:
        body = "\n".join(
            f"[{clock(s.start)} – {clock(s.end)}] {_text(s, options)}" for s in _spoken(segments)
        )
    else:
        body = "\n\n".join(paragraphs(segments, options))
    # The byte order mark lets every Windows editor recognise UTF-8.
    return ("\ufeff" + body.replace("\n", "\r\n") + "\r\n").encode("utf-8")


def to_srt(recording: Recording, segments: list[Segment], options: Options) -> bytes:
    blocks = [
        f"{i}\r\n{_subtitle_clock(s.start, ',')} --> {_subtitle_clock(s.end, ',')}\r\n{_text(s, options)}\r\n"
        for i, s in enumerate(_spoken(segments), 1)
    ]
    return ("\ufeff" + "\r\n".join(blocks)).encode("utf-8")


def to_vtt(recording: Recording, segments: list[Segment], options: Options) -> bytes:
    blocks = [
        f"{_subtitle_clock(s.start, '.')} --> {_subtitle_clock(s.end, '.')}\n"
        + _text(s, options).replace("&", "&amp;").replace("<", "&lt;")
        + "\n"
        for s in _spoken(segments)
    ]
    return ("WEBVTT\n\n" + "\n".join(blocks)).encode("utf-8")


def to_json(recording: Recording, segments: list[Segment], options: Options) -> bytes:
    data = {
        "file": recording.filename,
        "duration": round(recording.duration, 3),
        "language": recording.detected_language or recording.language,
        "model": recording.model,
        "text": "\n\n".join(paragraphs(segments, options)),
        "segments": [
            {
                "start": round(s.start, 3),
                "end": round(s.end, 3),
                "text": s.text,
                "confidence": s.confidence,
                "score": round(s.score, 3),
                "language": s.language,
                "edited": s.edited,
                "reviewed": s.reviewed,
            }
            for s in segments
        ],
    }
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def to_docx(recording: Recording, segments: list[Segment], options: Options) -> bytes:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    grey = RGBColor(0x5B, 0x64, 0x72)
    document = Document()
    document.core_properties.title = _CONTROL.sub("", recording.filename)[:250]
    document.core_properties.author = APP_NAME
    document.core_properties.language = "az-AZ"
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.3)
    section.top_margin = section.bottom_margin = Cm(2)

    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.element.rPr.rFonts.set(qn("w:cs"), "Calibri")
    language = normal.element.rPr.makeelement(qn("w:lang"), {qn("w:val"): "az-Latn-AZ"})
    normal.element.rPr.append(language)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing = 1.25

    title = document.add_heading(_CONTROL.sub("", Path(recording.filename).stem), level=1)
    title.paragraph_format.space_before = Pt(0)
    for run in title.runs:
        run.font.name, run.font.size, run.font.color.rgb = "Calibri", Pt(18), RGBColor(0x14, 0x1B, 0x2A)
    summary = document.add_paragraph()
    summary.paragraph_format.space_after = Pt(2)
    run = summary.add_run("  ·  ".join(f"{k}: {v}" for k, v in details(recording)[1:]))
    run.font.size, run.font.color.rgb = Pt(9), grey
    note = document.add_paragraph()
    note.paragraph_format.space_after = Pt(14)
    run = note.add_run(UNCERTAIN_NOTE if options.mark_uncertain else PLAIN_NOTE)
    run.font.size, run.font.color.rgb, run.italic = Pt(9), grey, True

    if options.timestamps:
        table = document.add_table(rows=0, cols=2)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        table.autofit = False
        for segment in _spoken(segments):
            left, right = table.add_row().cells
            left.width, right.width = Cm(2.4), Cm(14)
            left.paragraphs[0].paragraph_format.space_after = Pt(5)
            right.paragraphs[0].paragraph_format.space_after = Pt(5)
            run = left.paragraphs[0].add_run(clock(segment.start))
            run.font.size, run.font.color.rgb = Pt(9.5), grey
            right.paragraphs[0].add_run(_CONTROL.sub("", _text(segment, options)))
    else:
        for paragraph in paragraphs(segments, options):
            document.add_paragraph(_CONTROL.sub("", paragraph))
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def to_pdf(recording: Recording, segments: list[Segment], options: Options) -> bytes:
    from fpdf import FPDF

    class Page(FPDF):
        def footer(self) -> None:
            self.set_y(-14)
            self.set_font("Text", size=8)
            self.set_text_color(120, 128, 140)
            self.cell(0, 8, f"{self.page_no()} / {{nb}}", align="C")

    pdf = Page(format="A4")
    pdf.add_font("Text", "", str(ASSETS / "DejaVuSans.ttf"))
    pdf.add_font("Text", "B", str(ASSETS / "DejaVuSans-Bold.ttf"))
    pdf.set_title(recording.filename)
    pdf.set_creator(APP_NAME)
    pdf.set_lang("az-AZ")
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(True, margin=20)
    pdf.add_page()

    def clean(text: str) -> str:
        # Characters the font does not have (emoji, for example) would print as empty boxes.
        known = pdf.fonts["text"].cmap
        return "".join(c if c in "\n" or ord(c) in known else "" for c in _CONTROL.sub("", text))

    pdf.set_font("Text", "B", 15)
    pdf.set_text_color(20, 27, 42)
    pdf.multi_cell(0, 8, clean(Path(recording.filename).stem), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(1)
    pdf.set_font("Text", size=8)
    pdf.set_text_color(91, 100, 114)
    summary = "  ·  ".join(f"{k}: {v}" for k, v in details(recording)[1:])
    pdf.multi_cell(0, 4.6, clean(summary), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.multi_cell(
        0, 4.6, UNCERTAIN_NOTE if options.mark_uncertain else PLAIN_NOTE, new_x="LMARGIN", new_y="NEXT", align="L"
    )
    pdf.ln(5)

    pdf.set_font("Text", size=10)
    if options.timestamps:
        for segment in _spoken(segments):
            if pdf.will_page_break(12):
                pdf.add_page()
            pdf.set_font("Text", size=8.5)
            pdf.set_text_color(91, 100, 114)
            pdf.cell(20, 6, clock(segment.start))
            pdf.set_font("Text", size=10)
            pdf.set_text_color(28, 35, 48)
            pdf.set_left_margin(40)
            pdf.multi_cell(0, 6, clean(_text(segment, options)), new_x="LMARGIN", new_y="NEXT", align="L")
            pdf.set_left_margin(20)
            pdf.set_x(20)
            pdf.ln(1.5)
    else:
        pdf.set_text_color(28, 35, 48)
        for paragraph in paragraphs(segments, options):
            pdf.multi_cell(0, 6.2, clean(paragraph), new_x="LMARGIN", new_y="NEXT", align="L")
            pdf.ln(3)
    return bytes(pdf.output())


FORMATS: dict[str, tuple[Callable, str]] = {
    "txt": (to_txt, "text/plain; charset=utf-8"),
    "docx": (to_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "pdf": (to_pdf, "application/pdf"),
    "srt": (to_srt, "application/x-subrip; charset=utf-8"),
    "vtt": (to_vtt, "text/vtt; charset=utf-8"),
    "json": (to_json, "application/json"),
}


def attachment(filename: str) -> str:
    fallback = re.sub(r'[^A-Za-z0-9._ \-]', "_", filename)
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"


__all__ = ["FORMATS", "Options", "attachment", "clock"]
