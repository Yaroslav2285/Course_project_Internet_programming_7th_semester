"""Скрипт сборки итоговой пояснительной записки Microsoft Word (.docx).

Оформляет документ строго по приоритету:
  Методические указания кафедры ИБ ТулГУ > Памятка по ГОСТам (ГОСТ 7.32-2017, ЕСПД).
Параметры оформления:
- А4, поля: левое 30 мм, правое 15 мм, верхнее 20 мм, нижнее 20 мм;
- шрифт Times New Roman 14 пт, межстрочный интервал точно 21 пт, выравнивание по ширине,
  абзацный отступ 1,25 см;
- нумерация страниц сквозная в правом нижнем углу (титульный лист без номера);
- заголовки таблиц «Таблица N – Название» над правым верхним углом таблицы (методика ТулГУ);
- подписи рисунков «Рисунок N – Название» снизу по центру;
- вставка всех 18 реальных PNG-изображений (8 диаграмм, 2 графика ML, 8 скриншотов).
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Mm, Pt

OUTPUT_DOCX = Path("Пояснительная_записка_КР.docx")
FULL_NOTE_TXT = Path("docs/full_note_ready_for_word.txt")
APPENDIX_A_TXT = Path("docs/appendix_a_listing.txt")
APPENDIX_B_TXT = Path("docs/09_deployment_act_template.txt")

# Карта соответствия номера рисунка и файла PNG
FIGURE_FILES: dict[int, Path] = {
    1: Path("docs/diagrams/png/fig_01.png"),
    2: Path("docs/diagrams/png/fig_02.png"),
    3: Path("docs/diagrams/png/fig_03.png"),
    4: Path("docs/diagrams/png/fig_04.png"),
    5: Path("docs/diagrams/png/fig_05.png"),
    6: Path("docs/diagrams/png/fig_06.png"),
    7: Path("docs/diagrams/png/fig_07.png"),
    8: Path("ml/artifacts/roc_pr_curves.png"),
    9: Path("ml/artifacts/feature_importance.png"),
    10: Path("docs/diagrams/png/fig_10.png"),
    11: Path("docs/screenshots/Register.png"),
    12: Path("docs/screenshots/Auth.png"),
    13: Path("docs/screenshots/main_page.png"),
    14: Path("docs/screenshots/Load_archive.png"),
    15: Path("docs/screenshots/Analysis_and_refactor.png"),
    16: Path("docs/screenshots/Report.png"),
    17: Path("docs/screenshots/Report_json.png"),
    18: Path("docs/screenshots/Report_pdf.png"),
}

STRUCTURAL_HEADERS = {
    "СОДЕРЖАНИЕ",
    "ВВЕДЕНИЕ",
    "ЗАКЛЮЧЕНИЕ",
    "СПИСОК ИСПОЛЬЗОВАННОЙ ЛИТЕРАТУРЫ",
    "Список использованной литературы",
    "ПРИЛОЖЕНИЯ",
}

MAJOR_SECTION_RE = re.compile(r"^[1-5]\s+[А-ЯЁA-Z]")
SUBSECTION_RE = re.compile(r"^[1-5]\.\d+(\.\d+)?\s+")
FIG_CAPTION_RE = re.compile(r"^Рисунок\s+(\d+)\s+[–-]\s+(.+)$")
TABLE_CAPTION_RE = re.compile(r"^Таблица\s+(\d+)\s+[–-]\s+(.+)$")


def _configure_page_and_styles(doc: Document) -> None:
    """Настраивает формат А4, поля ЕСПД, шрифт TNR 14 / 21 pt и нумерацию справа внизу."""
    section = doc.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.left_margin = Mm(30)
    section.right_margin = Mm(15)
    section.top_margin = Mm(20)
    section.bottom_margin = Mm(20)
    # Особый колонтитул первой страницы: титульный лист без номера, но считается 1-й стр.
    section.different_first_page_header_footer = True

    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = fp.add_run()
    run.font.name = "Times New Roman"
    run.font.size = Pt(12)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(14)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    normal.paragraph_format.line_spacing = Pt(21)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def _add_body_paragraph(
    doc: Document,
    text: str,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
    bold: bool = False,
    indent: bool = True,
    size_pt: int = 14,
    line_pt: int = 21,
    font_name: str = "Times New Roman",
) -> None:
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.first_line_indent = Cm(1.25) if indent else Cm(0)
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    p.paragraph_format.line_spacing = Pt(line_pt)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(text)
    r.font.name = font_name
    r.font.size = Pt(size_pt)
    r.bold = bold


def _add_styled_table(doc: Document, rows: list[list[str]]) -> None:
    """Создаёт аккуратную Word-таблицу с границами (TNR 12 пт, одинарный интервал)."""
    if not rows:
        return
    num_cols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=num_cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Добавляем тонкие чёрные границы таблицы (стандарт ЕСПД/ГОСТ)
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)

    for r_idx, row_vals in enumerate(rows):
        for c_idx in range(num_cols):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            cell = table.cell(r_idx, c_idx)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            run = p.add_run(val.strip())
            run.font.name = "Times New Roman"
            run.font.size = Pt(11 if num_cols >= 6 else 12)
            run.bold = r_idx == 0

    # Небольшой отступ после таблицы
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(6)


def _add_title_page(doc: Document) -> None:
    """Формирует Титульный лист строго по форме Приложения 2 методички ТулГУ."""
    lines_top = [
        ("МИНОБРНАУКИ РОССИИ", True, 12),
        ("ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ БЮДЖЕТНОЕ ОБРАЗОВАТЕЛЬНОЕ", True, 12),
        ("УЧРЕЖДЕНИЕ ВЫСШЕГО ОБРАЗОВАНИЯ", True, 12),
        ("«ТУЛЬСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ»", True, 12),
        ("", False, 14),
        ("Институт прикладной математики и компьютерных наук", False, 14),
        ("Кафедра «Информационная безопасность»", False, 14),
        ("", False, 14),
        ("", False, 14),
        ("Разработка системы автоматического рефакторинга legacy-кода", True, 14),
        ("с использованием статического анализа и ML", True, 14),
        ("", False, 14),
        ("ПОЯСНИТЕЛЬНАЯ ЗАПИСКА", True, 14),
        ("к курсовой работе", False, 14),
        ("по дисциплине «ИНТЕРНЕТ-ПРОГРАММИРОВАНИЕ»", False, 14),
        ("", False, 14),
        ("", False, 14),
    ]
    for txt, is_bold, sz in lines_top:
        _add_body_paragraph(
            doc, txt, align=WD_ALIGN_PARAGRAPH.CENTER, bold=is_bold, indent=False, size_pt=sz, line_pt=18
        )

    _add_body_paragraph(
        doc,
        "Студент гр. <<ГРУППА>>       ________________       <<И.О. ФАМИЛИЯ>>",
        align=WD_ALIGN_PARAGRAPH.LEFT,
        indent=False,
        line_pt=18,
    )
    _add_body_paragraph(
        doc,
        "                                          (подпись и дата)",
        align=WD_ALIGN_PARAGRAPH.LEFT,
        indent=False,
        size_pt=10,
        line_pt=14,
    )
    _add_body_paragraph(doc, "", indent=False, line_pt=18)
    _add_body_paragraph(
        doc,
        "Руководитель <<ДОЛЖНОСТЬ>>   ________________       <<И.О. ФАМИЛИЯ>>",
        align=WD_ALIGN_PARAGRAPH.LEFT,
        indent=False,
        line_pt=18,
    )
    _add_body_paragraph(
        doc,
        "                                          (подпись и дата)",
        align=WD_ALIGN_PARAGRAPH.LEFT,
        indent=False,
        size_pt=10,
        line_pt=14,
    )
    for _ in range(4):
        _add_body_paragraph(doc, "", indent=False, line_pt=18)
    _add_body_paragraph(
        doc, "ТУЛА <<ГОД>>", align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, size_pt=14, line_pt=18
    )


def _insert_figure(doc: Document, fig_num: int, caption: str) -> None:
    """Вставляет PNG-изображение по центру с подписью «Рисунок N – Название» снизу."""
    img_path = FIGURE_FILES.get(fig_num)
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.first_line_indent = Cm(0)
    p_img.paragraph_format.space_before = Pt(6)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.paragraph_format.line_spacing = 1.0

    if img_path is not None and img_path.exists():
        run = p_img.add_run()
        # Подбираем комфортную ширину для А4 (полоса набора 16,5 см)
        width_cm = 15.8 if fig_num <= 10 else 15.2
        run.add_picture(str(img_path), width=Cm(width_cm))
    else:
        r = p_img.add_run(f"[Изображение не найдено: {img_path}]")
        r.font.name = "Times New Roman"
        r.font.size = Pt(12)

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.first_line_indent = Cm(0)
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(8)
    p_cap.paragraph_format.line_spacing = 1.0
    rc = p_cap.add_run(f"Рисунок {fig_num} – {caption}")
    rc.font.name = "Times New Roman"
    rc.font.size = Pt(12)


def main() -> None:
    """Собирает полный файл Пояснительная_записка_КР.docx."""
    if not FULL_NOTE_TXT.exists():
        raise FileNotFoundError(f"Не найден файл {FULL_NOTE_TXT}")

    # Генерируем диаграммы, если их ещё нет
    if not (Path("docs/diagrams/png/fig_01.png")).exists():
        from scripts.render_diagrams import main as render_all_diagrams

        render_all_diagrams()

    doc = Document()
    _configure_page_and_styles(doc)

    # Страница 1: Титульный лист
    _add_title_page(doc)

    # Страница 2: Бланк задания (Приложение 1)
    doc.add_page_break()
    task_text = Path("docs/01_task_form.txt").read_text(encoding="utf-8").splitlines()
    for idx, line in enumerate(task_text):
        is_center = idx in {0, 2, 3}
        _add_body_paragraph(
            doc,
            line,
            align=WD_ALIGN_PARAGRAPH.CENTER if is_center else WD_ALIGN_PARAGRAPH.LEFT,
            bold=idx == 2,
            indent=False,
            line_pt=18,
        )

    # Основной текст записки начиная с СОДЕРЖАНИЯ
    raw_lines = FULL_NOTE_TXT.read_text(encoding="utf-8").splitlines()
    start_idx = next(i for i, ln in enumerate(raw_lines) if ln.strip() == "СОДЕРЖАНИЕ")
    body_lines = raw_lines[start_idx:]

    i = 0
    while i < len(body_lines):
        line = body_lines[i].strip()

        # Пропускаем текстовые заглушки картинок — картинки вставляем прямо перед подписью «Рисунок N»
        if line.startswith("<<ВСТАВИТЬ РИСУНОК") or line.startswith("<<ВСТАВИТЬ ГРАФИК") or line.startswith("<<ВСТАВИТЬ СКРИНШОТ"):
            i += 1
            continue

        if not line:
            i += 1
            continue

        # Структурные элементы (СОДЕРЖАНИЕ, ВВЕДЕНИЕ, ЗАКЛЮЧЕНИЕ, СПИСОК ЛИТЕРАТУРЫ, ПРИЛОЖЕНИЯ)
        if line in STRUCTURAL_HEADERS:
            doc.add_page_break()
            _add_body_paragraph(
                doc, line.upper(), align=WD_ALIGN_PARAGRAPH.CENTER, bold=True, indent=False
            )
            i += 1
            continue

        # Основные разделы 1–5 (с новой страницы, с абзацного отступа, без точки)
        if MAJOR_SECTION_RE.match(line):
            doc.add_page_break()
            _add_body_paragraph(doc, line, align=WD_ALIGN_PARAGRAPH.LEFT, bold=True, indent=True)
            i += 1
            continue

        # Подразделы (2.1, 2.2, 3.8 и т.д.)
        if SUBSECTION_RE.match(line):
            _add_body_paragraph(doc, line, align=WD_ALIGN_PARAGRAPH.LEFT, bold=True, indent=True)
            i += 1
            continue

        # Подпись рисунка -> вставляем саму PNG-картинку и подпись
        fig_match = FIG_CAPTION_RE.match(line)
        if fig_match:
            _insert_figure(doc, int(fig_match.group(1)), fig_match.group(2))
            i += 1
            continue

        # Заголовок таблицы (по методичке ТулГУ — над правым верхним углом!) + сбор строк таблицы
        tbl_match = TABLE_CAPTION_RE.match(line)
        if tbl_match:
            _add_body_paragraph(
                doc,
                f"Таблица {tbl_match.group(1)} – {tbl_match.group(2)}",
                align=WD_ALIGN_PARAGRAPH.RIGHT,
                bold=False,
                indent=False,
                size_pt=12,
                line_pt=16,
            )
            i += 1
            table_rows: list[list[str]] = []
            while i < len(body_lines) and " | " in body_lines[i]:
                table_rows.append([cell.strip() for cell in body_lines[i].split(" | ")])
                i += 1
            _add_styled_table(doc, table_rows)
            continue

        # Формулы (1) и (2)
        if line.endswith("(1)") or line.endswith("(2)"):
            _add_body_paragraph(
                doc, line, align=WD_ALIGN_PARAGRAPH.RIGHT, indent=False, size_pt=13, line_pt=21
            )
            i += 1
            continue

        # Обычный абзац основного текста
        _add_body_paragraph(doc, line)
        i += 1

    # Приложение А — Листинг ключевых файлов (Consolas 9 пт, интервал 1.0)
    if APPENDIX_A_TXT.exists():
        doc.add_page_break()
        _add_body_paragraph(
            doc, "ПРИЛОЖЕНИЕ А", align=WD_ALIGN_PARAGRAPH.RIGHT, bold=True, indent=False, line_pt=18
        )
        _add_body_paragraph(
            doc,
            "ЛИСТИНГ КЛЮЧЕВЫХ ФАЙЛОВ ПРОГРАММНОГО СРЕДСТВА",
            align=WD_ALIGN_PARAGRAPH.CENTER,
            bold=True,
            indent=False,
            line_pt=18,
        )
        listing_lines = APPENDIX_A_TXT.read_text(encoding="utf-8").splitlines()[3:]
        for code_line in listing_lines:
            _add_body_paragraph(
                doc,
                code_line,
                align=WD_ALIGN_PARAGRAPH.LEFT,
                indent=False,
                size_pt=9,
                line_pt=11,
                font_name="Consolas",
            )

    # Приложение Б — Шаблон акта о внедрении
    if APPENDIX_B_TXT.exists():
        doc.add_page_break()
        for act_line in APPENDIX_B_TXT.read_text(encoding="utf-8").splitlines():
            _add_body_paragraph(
                doc, act_line, align=WD_ALIGN_PARAGRAPH.LEFT, indent=False, size_pt=12, line_pt=16
            )

    doc.save(str(OUTPUT_DOCX))
    print(f"Готово! Сформирован документ: {OUTPUT_DOCX.resolve()}")


if __name__ == "__main__":
    main()
