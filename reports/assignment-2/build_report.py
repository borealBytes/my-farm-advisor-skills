"""Build the Assignment 2 field-comparison PDF report.

This script is intentionally outside the reusable EDA subskill.  It does not
read raw grower data and does not regenerate any figure or table.  It lays out
the ten already-approved figures and the numbers from the approved synthesis in
a standalone PDF.

Requires ``reportlab`` (``pip install reportlab``) and ``pillow``.

Usage:
    python reports/assignment-2/build_report.py
    python reports/assignment-2/build_report.py --figures-dir /path/to/figures \
        --output /path/to/report.pdf
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image as PILImage

# reportlab may live in a local target directory in this environment.
_LOCAL_LIBS = Path("/tmp/opencode/pylibs")
if _LOCAL_LIBS.is_dir() and str(_LOCAL_LIBS) not in sys.path:
    sys.path.insert(0, str(_LOCAL_LIBS))

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER, TA_LEFT  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    BaseDocTemplate,
    Frame,
    HRFlowable,
    Image,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIGURES = Path(
    os.environ.get(
        "DATA_PIPELINE_DATA_ROOT", "/home/coder/my-farm-advisor-runtime"
    )
) / "data-pipeline/eda/field-comparison/assignment2/figures"
DEFAULT_OUTPUT = REPO_ROOT / "reports/assignment-2/field-comparison-report.pdf"

PAGE_W, PAGE_H = A4
MARGIN_X = 0.78 * inch
MARGIN_TOP = 0.92 * inch
MARGIN_BOTTOM = 0.78 * inch
CONTENT_W = PAGE_W - 2 * MARGIN_X

INK = colors.HexColor("#1F2933")
GREY = colors.HexColor("#5B6570")
LIGHT_GREY = colors.HexColor("#D9DEE4")
ACCENT = colors.HexColor("#2C7FB8")
ACCENT_DARK = colors.HexColor("#1B4F72")
ACCENT_SOFT = colors.HexColor("#EAF3F9")
WARM = colors.HexColor("#D95F02")
PURPLE = colors.HexColor("#7570B3")
RULE = colors.HexColor("#B9C6D1")


def _register_fonts() -> None:
    """Register DejaVu so en dashes, minus signs, and Greek letters render."""
    import matplotlib

    font_dir = Path(matplotlib.get_data_path()) / "fonts/ttf"
    pdfmetrics.registerFont(TTFont("Body", font_dir / "DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("Body-Bold", font_dir / "DejaVuSans-Bold.ttf"))
    pdfmetrics.registerFont(TTFont("Body-Oblique", font_dir / "DejaVuSans-Oblique.ttf"))
    pdfmetrics.registerFont(
        TTFont("Body-BoldOblique", font_dir / "DejaVuSans-BoldOblique.ttf")
    )
    pdfmetrics.registerFontFamily(
        "Body",
        normal="Body",
        bold="Body-Bold",
        italic="Body-Oblique",
        boldItalic="Body-BoldOblique",
    )


def _styles() -> dict[str, ParagraphStyle]:
    return {
        "title": ParagraphStyle(
            "Title",
            fontName="Body-Bold",
            fontSize=30,
            leading=35,
            textColor=ACCENT_DARK,
            alignment=TA_LEFT,
            spaceAfter=8,
        ),
        "subtitle": ParagraphStyle(
            "Subtitle",
            fontName="Body",
            fontSize=13.5,
            leading=19,
            textColor=GREY,
            spaceAfter=4,
        ),
        "kicker": ParagraphStyle(
            "Kicker",
            fontName="Body-Bold",
            fontSize=9.2,
            leading=12,
            textColor=ACCENT,
            spaceAfter=10,
        ),
        "h1": ParagraphStyle(
            "H1",
            fontName="Body-Bold",
            fontSize=15.5,
            leading=20,
            textColor=ACCENT_DARK,
            spaceBefore=2,
            spaceAfter=4,
        ),
        "h2": ParagraphStyle(
            "H2",
            fontName="Body-Bold",
            fontSize=11.4,
            leading=15,
            textColor=ACCENT_DARK,
            spaceBefore=8,
            spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "Body",
            fontName="Body",
            fontSize=9.7,
            leading=13.7,
            textColor=INK,
            spaceAfter=6,
            alignment=TA_LEFT,
        ),
        "bullet": ParagraphStyle(
            "Bullet",
            fontName="Body",
            fontSize=9.5,
            leading=13.2,
            textColor=INK,
            leftIndent=13,
            bulletIndent=3,
            bulletFontName="Body",
            bulletFontSize=9.5,
            spaceAfter=2.5,
        ),
        "caption": ParagraphStyle(
            "Caption",
            fontName="Body",
            fontSize=8.2,
            leading=11.2,
            textColor=GREY,
            spaceBefore=3,
            spaceAfter=2,
            alignment=TA_LEFT,
        ),
        "caption_title": ParagraphStyle(
            "CaptionTitle",
            fontName="Body-Bold",
            fontSize=8.7,
            leading=11.4,
            textColor=INK,
            spaceBefore=4,
            spaceAfter=1,
        ),
        "table": ParagraphStyle(
            "TableCell",
            fontName="Body",
            fontSize=8.3,
            leading=10.6,
            textColor=INK,
        ),
        "table_head": ParagraphStyle(
            "TableHead",
            fontName="Body-Bold",
            fontSize=8.3,
            leading=10.6,
            textColor=colors.white,
        ),
        "small": ParagraphStyle(
            "Small",
            fontName="Body",
            fontSize=7.8,
            leading=10.4,
            textColor=GREY,
        ),
        "toc": ParagraphStyle(
            "TOC",
            fontName="Body",
            fontSize=8.8,
            leading=13.2,
            textColor=INK,
        ),
    }


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


def _bullet(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style, bulletText="\u2022")


def _figure(
    path: Path,
    number: str,
    title: str,
    note: str,
    styles: dict[str, ParagraphStyle],
    width: float = CONTENT_W,
) -> KeepTogether:
    with PILImage.open(path) as im:
        ratio = im.height / im.width
    height = width * ratio
    flow = [
        Image(str(path), width=width, height=height),
        _p(f"Figure {number} \u2014 {title}", styles["caption_title"]),
        _p(note, styles["caption"]),
    ]
    return KeepTogether(flow)


def _section(number: str, title: str, styles: dict[str, ParagraphStyle]) -> list:
    return [
        _p(f"{number}. {title}", styles["h1"]),
        HRFlowable(
            width="100%", thickness=1.1, color=ACCENT, spaceBefore=1, spaceAfter=9
        ),
    ]


def _callout(text: str, styles: dict[str, ParagraphStyle]) -> Table:
    table = Table([[Paragraph(text, styles["body"])]], colWidths=[CONTENT_W])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ACCENT_SOFT),
                ("LINEBEFORE", (0, 0), (0, -1), 3.2, ACCENT),
                ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9DDEA")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def _table(
    rows: list[list[str]],
    widths: list[float],
    styles: dict[str, ParagraphStyle],
    header: bool = True,
    align_right: set[int] | None = None,
) -> Table:
    align_right = align_right or set()
    data = []
    for r_index, row in enumerate(rows):
        style = styles["table_head"] if (header and r_index == 0) else styles["table"]
        data.append([Paragraph(str(cell), style) for cell in row])
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, LIGHT_GREY),
    ]
    if header:
        commands += [
            ("BACKGROUND", (0, 0), (-1, 0), ACCENT_DARK),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, ACCENT_DARK),
        ]
    for col in align_right:
        commands.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
    table.setStyle(TableStyle(commands))
    return table


def _cover_page(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFillColor(ACCENT_DARK)
    canvas.rect(0, PAGE_H - 0.42 * inch, PAGE_W, 0.42 * inch, stroke=0, fill=1)
    canvas.setFillColor(ACCENT)
    canvas.rect(0, PAGE_H - 0.52 * inch, PAGE_W, 0.10 * inch, stroke=0, fill=1)
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN_X, 0.62 * inch, PAGE_W - MARGIN_X, 0.62 * inch)
    canvas.setFont("Body", 7.4)
    canvas.setFillColor(GREY)
    canvas.drawString(
        MARGIN_X, 0.44 * inch, "Assignment 2 \u00b7 Field Comparison EDA"
    )
    canvas.drawRightString(
        PAGE_W - MARGIN_X, 0.44 * inch, "Generated from approved outputs"
    )
    canvas.restoreState()


def _content_page(canvas, doc) -> None:
    canvas.saveState()
    canvas.setStrokeColor(LIGHT_GREY)
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN_X, PAGE_H - 0.66 * inch, PAGE_W - MARGIN_X, PAGE_H - 0.66 * inch)
    canvas.setFont("Body", 7.3)
    canvas.setFillColor(GREY)
    canvas.drawString(
        MARGIN_X, PAGE_H - 0.58 * inch, "Assignment 2 \u00b7 Field Comparison EDA"
    )
    canvas.drawRightString(
        PAGE_W - MARGIN_X, PAGE_H - 0.58 * inch, "Approved EDA outputs"
    )
    canvas.line(MARGIN_X, 0.56 * inch, PAGE_W - MARGIN_X, 0.56 * inch)
    canvas.drawString(
        MARGIN_X, 0.38 * inch, "Descriptive only \u00b7 no soil analysis"
    )
    canvas.drawRightString(
        PAGE_W - MARGIN_X, 0.38 * inch, f"Page {doc.page}"
    )
    canvas.restoreState()


def _prep_images(figures_dir: Path, tmp_dir: Path, max_px: int = 1250) -> dict[str, Path]:
    """Downscale approved PNGs to compact JPEGs so the PDF stays small."""
    out: dict[str, Path] = {}
    for src in sorted(figures_dir.glob("*.png")):
        with PILImage.open(src) as im:
            rgb = im.convert("RGB")
            if rgb.width > max_px:
                height = round(rgb.height * max_px / rgb.width)
                rgb = rgb.resize((max_px, height), PILImage.LANCZOS)
            dest = tmp_dir / f"{src.stem}.jpg"
            rgb.save(dest, "JPEG", quality=80, optimize=True)
            out[src.stem] = dest
    return out


def _contents(styles: dict[str, ParagraphStyle]) -> Table:
    rows = [
        ("1  Dataset scope and comparison levels", "6  Weather: seasonal profiles"),
        ("2  Field boundaries: size and shape", "7  Weather: farm-year climate space"),
        ("3  Static geospatial map and sample coverage", "8  Key findings"),
        ("4  CDL crop history: sequences and transitions", "9  Limitations and assumptions"),
        ("5  CDL crop composition by farm-year", ""),
    ]
    data = [
        [Paragraph(left, styles["toc"]), Paragraph(right, styles["toc"])]
        for left, right in rows
    ]
    table = Table(data, colWidths=[3.35 * inch, 3.35 * inch])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ]
        )
    )
    return table


def _cover(styles: dict[str, ParagraphStyle]) -> list:
    at_a_glance = [
        ["At a glance", ""],
        ["Growers / farms", "3 / 3"],
        ["Selected fields", "30 (10 per farm; 5 corn + 5 soybeans)"],
        ["Crop history (CDL)", "2019\u20132023"],
        ["Weather (NASA POWER)", "2021\u20132025, 5 grid cells"],
        ["Approved figures / tables", "10 / 16"],
    ]
    table = _table(
        at_a_glance,
        [2.05 * inch, CONTENT_W - 2.05 * inch],
        styles,
        header=True,
    )
    return [
        Spacer(1, 0.55 * inch),
        _p("ASSIGNMENT 2 \u00b7 FIELD-COMPARISON EDA", styles["kicker"]),
        _p("Field Comparison EDA", styles["title"]),
        _p(
            "Three farms across Illinois, Iowa, and Nebraska: field boundaries, "
            "CDL crop history, and NASA POWER weather",
            styles["subtitle"],
        ),
        Spacer(1, 0.12 * inch),
        HRFlowable(width="100%", thickness=1.4, color=ACCENT, spaceAfter=14),
        _p(
            "This report summarizes the approved exploratory analysis for "
            "Assignment 2. It uses only the validated figures, tables, and "
            "synthesis already produced by the reusable field-comparison EDA "
            "workflow. No new analysis was run, no data were downloaded, and no "
            "existing figure was regenerated.",
            styles["body"],
        ),
        Spacer(1, 0.12 * inch),
        table,
        Spacer(1, 0.18 * inch),
        _callout(
            "<b>Scope note.</b> The 30 fields are a small, purposively selected "
            "sample. They do not represent their counties, their states, or all "
            "fields in the region. All statements in this report are descriptive.",
            styles,
        ),
        Spacer(1, 0.22 * inch),
        _p(
            "Prepared 2 December 2026 \u00b7 Report generation is kept outside "
            "the reusable EDA subskill.",
            styles["small"],
        ),
        Spacer(1, 0.28 * inch),
        _p("In this report", styles["h2"]),
        _contents(styles),
        PageBreak(),
    ]


def _scope(styles: dict[str, ParagraphStyle]) -> list:
    farm_rows = [
        ["Farm", "Grower ID", "County, state", "Fields", "Selected area (ha)", "UTM zone"],
        ["IL \u00b7 DeKalb", "il-dekalb-grower", "DeKalb, IL", "10", "1,721.7", "EPSG:32616"],
        ["IA \u00b7 Story", "ia-story-grower", "Story, IA", "10", "1,285.3", "EPSG:32615"],
        ["NE \u00b7 Hamilton", "ne-hamilton-grower", "Hamilton, NE", "10", "668.0", "EPSG:32614"],
        ["Total", "\u2014", "\u2014", "30", "3,675.0", "\u2014"],
    ]
    farm_table = _table(
        farm_rows,
        [1.12 * inch, 1.42 * inch, 1.05 * inch, 0.58 * inch, 1.08 * inch, 0.92 * inch],
        styles,
        align_right={3, 4},
    )
    layer_rows = [
        ["Data layer", "What it provides", "Coverage used here"],
        ["Field boundaries", "Grower field polygons in GeoJSON", "30 fields, 10 per farm"],
        ["CDL crop history", "USDA Cropland Data Layer dominant crop class", "2019\u20132023"],
        ["NASA POWER weather", "Daily temperature, precipitation, and derived GDD at 0.5\u00b0 \u00d7 0.625\u00b0 cells", "2021\u20132025, 5 cells"],
        ["County outlines", "Census TIGER 2025 county boundaries for map context only", "3 counties"],
    ]
    layer_table = _table(
        layer_rows,
        [1.35 * inch, 3.25 * inch, 1.55 * inch],
        styles,
    )
    return [
        *_section("1", "Dataset scope and comparison levels", styles),
        _p(
            "The analysis covers three growers in three states. Each farm contributes "
            "10 fields that are inside the farm's county, at least 40 ha in size, "
            "non-overlapping, and at least 1 km apart. Each farm's set contains five "
            "corn and five soybean fields by design, so crop comparisons are balanced "
            "by construction.",
            styles["body"],
        ),
        _p("Field counts, locations, and selected area", styles["h2"]),
        farm_table,
        _p(
            "Approximate field locations are shown in the projected farm panels in "
            "Figure A2 (page 4).",
            styles["small"],
        ),
        Spacer(1, 0.1 * inch),
        _p("Data layers", styles["h2"]),
        layer_table,
        Spacer(1, 0.12 * inch),
        _p("Comparison levels used", styles["h2"]),
        _bullet(
            "<b>Field level.</b> One field, or the 10 selected fields within a farm. "
            "Used for field size, shape, and selection coverage.",
            styles["bullet"],
        ),
        _bullet(
            "<b>Farm-group level.</b> All 10 fields in a farm combined for a year. "
            "Used for crop composition and year-to-year transitions.",
            styles["bullet"],
        ),
        _bullet(
            "<b>Weather-grid level.</b> NASA POWER grid cells, not fields. Used for "
            "seasonal temperature, precipitation, and growing degree days. Fields in "
            "the same cell receive identical daily weather values.",
            styles["bullet"],
        ),
        _p("Time windows", styles["h2"]),
        _bullet("CDL crop history: 2019\u20132023.", styles["bullet"]),
        _bullet("NASA POWER weather: 2021\u20132025.", styles["bullet"]),
        _bullet(
            "Overlap: 2021\u20132023. The two windows are shown side by side; no joint "
            "crop\u2013weather model is produced.",
            styles["bullet"],
        ),
        Spacer(1, 0.1 * inch),
        _callout(
            "<b>Not included.</b> No yield, management, input, or soil layer is used in "
            "this report or in the underlying EDA. See Section 9 for the full data "
            "boundaries and the soil-analysis confirmation.",
            styles,
        ),
        PageBreak(),
    ]


def _boundaries(images: dict[str, Path], styles: dict[str, ParagraphStyle]) -> list:
    return [
        *_section("2", "Field boundaries: size and shape", styles),
        _p(
            "The first group of figures describes the selected fields as physical "
            "parcels. A1 shows how field area is distributed within each farm. A4 adds "
            "shape through Polsby-Popper compactness. Area and perimeter are computed "
            "from each polygon in the farm's local UTM projection.",
            styles["body"],
        ),
        _figure(
            images["a1_field_size_distribution"],
            "A1",
            "Field-size distribution by farm",
            "Bars are sorted within each farm; the vertical mark is the within-farm "
            "median. Bar labels give field area in hectares.",
            styles,
        ),
        Spacer(1, 0.06 * inch),
        _bullet(
            "Selected fields range from 44 to 296 ha in Illinois, 44 to 217 ha in "
            "Iowa, and 46 to 117 ha in Nebraska; median area is 191, 139, and 61 ha.",
            styles["bullet"],
        ),
        _bullet(
            "The five largest fields hold about 80% of selected area in Illinois, 74% "
            "in Iowa, and 60% in Nebraska.",
            styles["bullet"],
        ),
        Spacer(1, 0.08 * inch),
        _figure(
            images["a4_boundary_geometry"],
            "A4",
            "Field area vs compactness and compactness distributions",
            "Left: projected field area against Polsby-Popper compactness (4\u03c0A/P\u00b2). "
            "Right: compactness distributions by farm. A circle is 1.0; a square is "
            "about 0.785.",
            styles,
        ),
        Spacer(1, 0.06 * inch),
        _bullet(
            "Median compactness is 0.29 in Illinois, 0.47 in Iowa, and 0.64 in "
            "Nebraska; Nebraska fields are the most compact in this sample.",
            styles["bullet"],
        ),
        _bullet(
            "Descriptive area\u2013compactness Spearman \u03c1 is \u22120.15 in Illinois, "
            "\u22120.52 in Iowa, and +0.38 in Nebraska (n = 10 each); pooled across all "
            "30 fields it is \u22120.38.",
            styles["bullet"],
        ),
        _bullet(
            "These values describe the 30 selected fields, not a county or statewide "
            "shape distribution.",
            styles["bullet"],
        ),
        PageBreak(),
    ]


def _map_and_coverage(
    images: dict[str, Path], styles: dict[str, ParagraphStyle]
) -> list:
    return [
        *_section("3", "Static geospatial map and sample coverage", styles),
        _p(
            "A2 places every selected field in a projected farm panel with a Census "
            "TIGER 2025 county outline for geographic context. A3 reports how the "
            "selected fields cover the eligible size groups in each farm's existing "
            "field pool.",
            styles["body"],
        ),
        _figure(
            images["a2_boundary_maps"],
            "A2",
            "Field boundary maps",
            "Polygons are coloured by boundary crop; panel titles give total area, area "
            "range, and crop counts. The county outline is context only.",
            styles,
            width=6.6 * inch,
        ),
        Spacer(1, 0.05 * inch),
        _bullet(
            "All 30 fields are shown at true scale. The boundary crop label matches the "
            "2023 CDL dominant class on all 30 fields.",
            styles["bullet"],
        ),
        Spacer(1, 0.06 * inch),
        _figure(
            images["a3_sample_coverage"],
            "A3",
            "Selected vs eligible sample coverage",
            "Eligible size quintiles are shown per farm and crop; filled markers are "
            "new fields drawn from the pool and open markers are pre-existing fields.",
            styles,
            width=6.4 * inch,
        ),
        Spacer(1, 0.05 * inch),
        _bullet(
            "Nebraska added 5 new corn and 5 new soybean fields, covering all five "
            "eligible size quintiles for both crops.",
            styles["bullet"],
        ),
        _bullet(
            "Illinois added 1 new corn and 4 new soybean fields; Iowa added 3 new corn "
            "and 2 new soybean fields, keeping the rest existing. Coverage reflects the "
            "purposive design, not random sampling.",
            styles["bullet"],
        ),
        PageBreak(),
    ]


def _cdl_sequences(
    images: dict[str, Path], styles: dict[str, ParagraphStyle]
) -> list:
    return [
        *_section("4", "CDL crop history: sequences and transitions", styles),
        _p(
            "The CDL figures describe what was classified as growing on each field "
            "from 2019 to 2023. CDL is a satellite-based classification product, not a "
            "farmer report or ground truth.",
            styles["body"],
        ),
        _figure(
            images["b1_crop_sequence"],
            "B1",
            "Dominant CDL crop by field and year",
            "Each row is one field and each column is one year. Rows are grouped as "
            "continuous corn (CC), corn\u2013soybean alternating (CS-ALT), "
            "corn\u2013soybean mixed (CS-MIX), and mixed (MX).",
            styles,
        ),
        Spacer(1, 0.05 * inch),
        _bullet(
            "The 30 fields produce 150 field-years across the five CDL years.",
            styles["bullet"],
        ),
        _bullet(
            "The grouping separates fields that repeat corn from fields that alternate "
            "or mix corn and soybeans.",
            styles["bullet"],
        ),
        Spacer(1, 0.08 * inch),
        _figure(
            images["b3_rotation_transitions"],
            "B3",
            "Year-to-year crop transitions and persistence",
            "Each matrix row is normalised to 100%; persistence bars match the matrix "
            "diagonal counts. Counts above bars are observed transitions.",
            styles,
        ),
        Spacer(1, 0.05 * inch),
        _bullet(
            "The 30 fields produce 120 year-to-year transitions; 118 have corn or "
            "soybeans in both years.",
            styles["bullet"],
        ),
        _bullet(
            "Corn followed corn in 46% of eligible transitions in Illinois (12 of 26), "
            "21% in Iowa (5 of 24), and 61% in Nebraska (17 of 28).",
            styles["bullet"],
        ),
        _bullet(
            "Soybean followed soybean in 0% of eligible transitions in all three farms "
            "(0 of 12, 0 of 16, and 0 of 12).",
            styles["bullet"],
        ),
        _bullet(
            "These are observed shares over four transitions per field, not rotation "
            "probabilities or a Markov estimate.",
            styles["bullet"],
        ),
        PageBreak(),
    ]


def _cdl_composition(
    images: dict[str, Path], styles: dict[str, ParagraphStyle]
) -> list:
    return [
        *_section("5", "CDL crop composition by farm-year", styles),
        _p(
            "B2 combines the 10 selected fields in each farm-year and shows the area "
            "share of each CDL class. This is a farm-group summary of the selected "
            "fields, not a county crop-acreage estimate.",
            styles["body"],
        ),
        _figure(
            images["b2_crop_composition"],
            "B2",
            "Crop composition by farm-year",
            "Each stacked bar is one farm-year and closes to 100%. Major corn and "
            "soybean shares are labelled; minor classes and unmapped area are shown "
            "separately.",
            styles,
        ),
        Spacer(1, 0.08 * inch),
        _p("What the composition shows", styles["h2"]),
        _bullet(
            "Corn's share of selected field area ranged from 53% to 92% in Illinois, "
            "36% to 69% in Iowa, and 42% to 82% in Nebraska.",
            styles["bullet"],
        ),
        _bullet(
            "Soybean's share ranged from 6% to 46% in Illinois, 30% to 62% in Iowa, and "
            "17% to 56% in Nebraska.",
            styles["bullet"],
        ),
        _bullet(
            "Minor crop classes were at or below 1.6% of area in every farm-year except "
            "Illinois in 2019, when fallow reached 11.2%.",
            styles["bullet"],
        ),
        _bullet(
            "Unmapped or No Data area was at or below 1.0% in every farm-year.",
            styles["bullet"],
        ),
        _bullet(
            "CDL is a classification product. These shares do not show why a field was "
            "in a particular crop, and they are not county or state acreage estimates.",
            styles["bullet"],
        ),
        Spacer(1, 0.1 * inch),
        _callout(
            "<b>By design.</b> Each farm contributes five corn and five soybean fields. "
            "The 5+5 mix is fixed by the selection, so these shares describe the selected "
            "fields and cannot estimate crop prevalence in the county or state.",
            styles,
        ),
        PageBreak(),
    ]


def _weather_seasons(
    images: dict[str, Path], styles: dict[str, ParagraphStyle]
) -> list:
    return [
        *_section("6", "Weather: seasonal profiles and growing seasons", styles),
        _p(
            "Weather comes from five NASA POWER grid cells: one in Illinois, two in "
            "Iowa, and two in Nebraska. These are grid-cell summaries, not on-farm "
            "measurements, and fields in the same cell share identical daily values.",
            styles["body"],
        ),
        _figure(
            images["c1_seasonal_climatology"],
            "C1",
            "Monthly climatology by farm, 2021\u20132025",
            "Farm mean lines are shown with observed min\u2013max bands. The shaded window "
            "is April\u2013September; sample sizes are cell-years.",
            styles,
            width=6.1 * inch,
        ),
        Spacer(1, 0.05 * inch),
        _bullet(
            "Averaged over April\u2013September, monthly mean temperature was 18.6 \u00b0C "
            "in Illinois, 19.7 \u00b0C in Iowa, and 20.9 \u00b0C in Nebraska.",
            styles["bullet"],
        ),
        _bullet(
            "July mean monthly precipitation was about 125 mm in Illinois, 125 mm in "
            "Iowa, and 105 mm in Nebraska.",
            styles["bullet"],
        ),
        Spacer(1, 0.08 * inch),
        _figure(
            images["c2_growing_season_distributions"],
            "C2",
            "Growing-season precipitation and GDD distributions",
            "Cell-year points, cell means, and farm means are shown for April\u2013September "
            "precipitation and growing degree days.",
            styles,
            width=6.1 * inch,
        ),
        Spacer(1, 0.05 * inch),
        _bullet(
            "April\u2013September precipitation averaged 509 mm in Illinois, 516 mm in "
            "Iowa, and 447 mm in Nebraska; observed ranges were 404\u2013627 mm, "
            "348\u2013714 mm, and 348\u2013585 mm.",
            styles["bullet"],
        ),
        _bullet(
            "GDD averaged 1,655 in Illinois, 1,852 in Iowa, and 2,051 in Nebraska; "
            "observed ranges were 1,543\u20131,753, 1,706\u20131,979, and 1,932\u20132,166.",
            styles["bullet"],
        ),
        PageBreak(),
    ]


def _climate_space(
    images: dict[str, Path], styles: dict[str, ParagraphStyle]
) -> list:
    weather_rows = [
        ["Farm", "Apr\u2013Sep temp (\u00b0C)", "Apr\u2013Sep precip (mm)", "GDD", "Cells"],
        ["IL", "18.6", "509 (404\u2013627)", "1,655 (1,543\u20131,753)", "1"],
        ["IA", "19.7", "516 (348\u2013714)", "1,852 (1,706\u20131,979)", "2"],
        ["NE", "20.9", "447 (348\u2013585)", "2,051 (1,932\u20132,166)", "2"],
    ]
    weather_table = _table(
        weather_rows,
        [0.55 * inch, 1.35 * inch, 1.65 * inch, 1.85 * inch, 0.65 * inch],
        styles,
        align_right={1, 2, 3, 4},
    )
    return [
        *_section("7", "Weather: farm-year climate space", styles),
        _p(
            "C3 places each farm-year in precipitation\u2013GDD space and separates the "
            "underlying weather cells. Filled markers are farm-year means and open "
            "markers are individual cell-years.",
            styles["body"],
        ),
        _figure(
            images["c3_climate_space"],
            "C3",
            "Farm-year climate space, 2021\u20132025",
            "Illinois has one cluster, Iowa and Nebraska each have two. Every filled "
            "farm-year marker shows its two-digit year.",
            styles,
        ),
        Spacer(1, 0.05 * inch),
        _bullet(
            "Illinois has one weather cell; Iowa and Nebraska each have two.",
            styles["bullet"],
        ),
        _bullet(
            "Farm-year values are equal-weight averages across the farm's cells, not "
            "area-weighted field averages.",
            styles["bullet"],
        ),
        _bullet(
            "Nebraska farm-years sit at higher GDD and mostly lower precipitation; "
            "Illinois farm-years sit at lower GDD.",
            styles["bullet"],
        ),
        _bullet(
            "Iowa's two cells produce a wider within-farm spread than Illinois's single "
            "cell.",
            styles["bullet"],
        ),
        _p("Weather summary", styles["h2"]),
        weather_table,
        Spacer(1, 0.06 * inch),
        _p(
            "These are five-year summaries for 2021\u20132025. They are not long-term "
            "climate normals, and observed ranges are not confidence intervals.",
            styles["small"],
        ),
        PageBreak(),
    ]


def _findings(styles: dict[str, ParagraphStyle]) -> list:
    return [
        *_section("8", "Key findings across the three themes", styles),
        _p(
            "The findings below are descriptive. They report what the selected fields, "
            "farm groups, and weather cells show; they do not test causes or predict "
            "outcomes.",
            styles["body"],
        ),
        _p("Field boundaries", styles["h2"]),
        _bullet(
            "Field size is very uneven within each farm. The five largest fields hold "
            "about 80% of selected area in Illinois, 74% in Iowa, and 60% in Nebraska.",
            styles["bullet"],
        ),
        _bullet(
            "Field shape differs by farm. Median compactness is 0.29 in Illinois, 0.47 "
            "in Iowa, and 0.64 in Nebraska.",
            styles["bullet"],
        ),
        _bullet(
            "The descriptive area\u2013compactness association is negative in Illinois "
            "(\u22120.15) and Iowa (\u22120.52), positive in Nebraska (+0.38), and "
            "negative when pooled (\u22120.38, n = 30).",
            styles["bullet"],
        ),
        _bullet(
            "Sample coverage of eligible size groups is uneven by design, especially in "
            "Illinois and Iowa; Nebraska covers all five quintiles for both crops.",
            styles["bullet"],
        ),
        _p("CDL crop history", styles["h2"]),
        _bullet(
            "Corn is the largest area share in most farm-years, with the widest range "
            "in Illinois (53\u201392%).",
            styles["bullet"],
        ),
        _bullet(
            "Corn repeats more often than soybeans in these short sequences: 46%, 21%, "
            "and 61% same-corn shares in Illinois, Iowa, and Nebraska. Soybean never "
            "followed soybean in the eligible transitions.",
            styles["bullet"],
        ),
        _bullet(
            "CDL is a classification product. Unmapped area is small (at or below 1.0% "
            "in every farm-year), but edge and minor classes remain.",
            styles["bullet"],
        ),
        _p("Weather", styles["h2"]),
        _bullet(
            "The farms have distinct seasonal temperature profiles: Nebraska is warmest "
            "(20.9 \u00b0C April\u2013September mean) and Illinois is coolest (18.6 \u00b0C).",
            styles["bullet"],
        ),
        _bullet(
            "Growing seasons vary widely from year to year. April\u2013September "
            "precipitation ranges span about 220 mm in Illinois, 370 mm in Iowa, and "
            "240 mm in Nebraska.",
            styles["bullet"],
        ),
        _bullet(
            "Weather replication is five cells, not 30 fields. Fields in one cell share "
            "an identical daily series.",
            styles["bullet"],
        ),
        _p("Cross-theme summary", styles["h2"]),
        _table(
            [
                [
                    "Farm",
                    "Fields",
                    "Median area (ha)",
                    "Median compactness",
                    "Corn share range",
                    "Apr\u2013Sep temp (\u00b0C)",
                    "Cells",
                ],
                ["IL", "10", "191.1", "0.29", "53\u201392%", "18.6", "1"],
                ["IA", "10", "139.3", "0.47", "36\u201369%", "19.7", "2"],
                ["NE", "10", "60.8", "0.64", "42\u201382%", "20.9", "2"],
            ],
            [0.5 * inch, 0.68 * inch, 0.95 * inch, 1.05 * inch, 1.3 * inch, 1.3 * inch, 0.55 * inch],
            styles,
            align_right={1, 2, 3, 4, 5, 6},
        ),
        Spacer(1, 0.08 * inch),
        _p(
            "Taken together, the boundaries, CDL, and weather views describe a small, "
            "deliberately chosen set of fields. They support structured comparison and "
            "further questions, but they are not a basis for county-level or "
            "farm-specific conclusions.",
            styles["body"],
        ),
        Spacer(1, 0.04 * inch),
        _callout(
            "<b>What the analysis does not show.</b> It does not estimate county or "
            "state crop acreage, rotation probabilities for other fields, a causal "
            "effect of weather on crop choice, an effect of field shape on yield or "
            "management, or any farm-specific recommendation.",
            styles,
        ),
        PageBreak(),
    ]


def _limitations(styles: dict[str, ParagraphStyle]) -> list:
    return [
        *_section("9", "Limitations, assumptions, and data boundaries", styles),
        _p("Sample and design", styles["h2"]),
        _bullet(
            "Three farms, 30 fields, 10 fields per farm (5 corn and 5 soybeans).",
            styles["bullet"],
        ),
        _bullet(
            "Fields were chosen purposively: at least 40 ha, inside the farm's county, "
            "non-overlapping, and at least 1 km apart. This is not a random sample.",
            styles["bullet"],
        ),
        _bullet(
            "The 5+5 crop mix is fixed by design, so crop comparisons are balanced by "
            "construction and cannot estimate crop prevalence.",
            styles["bullet"],
        ),
        _bullet(
            "Only three farms in three states are present. State, county, climate, farm "
            "size, and management are confounded; no farm-level inference is possible.",
            styles["bullet"],
        ),
        _p("Data limitations", styles["h2"]),
        _bullet(
            "CDL is a satellite-based classification, not ground truth. The raw CDL "
            "composition includes 0\u20135.7% unmapped or No Data pixels; within the "
            "selected-field farm-year summary it is at or below 1.0%.",
            styles["bullet"],
        ),
        _bullet(
            "CDL tables cover 2019\u20132023. No 2024 or 2025 crop history is used.",
            styles["bullet"],
        ),
        _bullet(
            "Weather is sampled at NASA POWER 0.5\u00b0 \u00d7 0.625\u00b0 grid cells. "
            "Illinois has one cell, Iowa has two, and Nebraska has two, so weather "
            "replication is five cells rather than 30 fields.",
            styles["bullet"],
        ),
        _bullet(
            "Weather covers 2021\u20132025 while CDL covers 2019\u20132023. The joint "
            "window is 2021\u20132023, and no joint crop\u2013weather model is produced.",
            styles["bullet"],
        ),
        _bullet(
            "C1 and C2 use cell-year aggregates. Observed min\u2013max bands and cell "
            "spreads are not confidence intervals, and five years are too few for "
            "distributional or trend inference.",
            styles["bullet"],
        ),
        _bullet(
            "County outlines come from the local Census TIGER 2025 layer and are used "
            "only for visual context.",
            styles["bullet"],
        ),
        _p("What was not analyzed", styles["h2"]),
        _bullet(
            "No yield, management, input, or soil analysis. No performance, practice, or "
            "soil-driven claim is supported.",
            styles["bullet"],
        ),
        _bullet(
            "No causal inference, predictive modeling, or farm-specific management "
            "recommendation.",
            styles["bullet"],
        ),
        _p("Assumptions", styles["h2"]),
        _bullet(
            "Field polygons are treated as the boundary of record. Their projected area "
            "agrees with the CSB area attribute within 0.2% on all 30 fields.",
            styles["bullet"],
        ),
        _bullet(
            "The CDL dominant class is treated as the crop for each field-year.",
            styles["bullet"],
        ),
        _bullet(
            "NASA POWER cell values apply to every field in that cell. Farm-year "
            "weather summaries use equal-weight cell averages, not area-weighted field "
            "averages.",
            styles["bullet"],
        ),
        _bullet(
            "The crop (2019\u20132023) and weather (2021\u20132025) windows are analyzed "
            "separately. No missing-data imputation or modeling was applied.",
            styles["bullet"],
        ),
        Spacer(1, 0.08 * inch),
        _p("Soil analysis confirmation", styles["h2"]),
        _callout(
            "<b>No soil analysis was required or conducted for this assignment.</b> No "
            "soil data layer was read or used. No soil property, soil test, or "
            "soil-driven comparison appears in any figure, table, or synthesis output.",
            styles,
        ),
        Spacer(1, 0.12 * inch),
        _p("Provenance and reproducibility", styles["h2"]),
        _p(
            "This report was generated from the approved Assignment 2 outputs: ten "
            "figures, sixteen tables, and the read-only synthesis. The dataset contract "
            "passes 96 checks and the output verifier passes 21 check groups, including "
            "figure and table hashes, 43 source inputs, and Phase 2 ancestry. Report "
            "generation is separate from the EDA subskill and does not regenerate "
            "figures or read raw data.",
            styles["body"],
        ),
    ]


def build(figures_dir: Path, output: Path) -> Path:
    _register_fonts()
    styles = _styles()
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="assignment2-report-") as tmp:
        images = _prep_images(figures_dir, Path(tmp))

        doc = BaseDocTemplate(
            str(output),
            pagesize=A4,
            leftMargin=MARGIN_X,
            rightMargin=MARGIN_X,
            topMargin=MARGIN_TOP,
            bottomMargin=MARGIN_BOTTOM,
            title="Assignment 2 \u2014 Field Comparison EDA Report",
            author="My Farm Advisor EDA workflow",
            subject="Field boundaries, CDL crop history, and NASA POWER weather",
        )
        frame = Frame(
            MARGIN_X,
            MARGIN_BOTTOM,
            CONTENT_W,
            PAGE_H - MARGIN_TOP - MARGIN_BOTTOM,
            id="content",
            leftPadding=0,
            rightPadding=0,
            topPadding=0,
            bottomPadding=0,
        )
        doc.addPageTemplates(
            [
                PageTemplate(id="cover", frames=[frame], onPage=_cover_page),
                PageTemplate(id="content", frames=[frame], onPage=_content_page),
            ]
        )

        story = []
        story += _cover(styles)
        story += _scope(styles)
        story += _boundaries(images, styles)
        story += _map_and_coverage(images, styles)
        story += _cdl_sequences(images, styles)
        story += _cdl_composition(images, styles)
        story += _weather_seasons(images, styles)
        story += _climate_space(images, styles)
        story += _findings(styles)
        story += _limitations(styles)

        # The first page uses the "cover" template.  Switch to the content
        # template before the cover's page break so later pages get the header.
        from reportlab.platypus import NextPageTemplate

        cover_break = next(
            i for i, item in enumerate(story) if isinstance(item, PageBreak)
        )
        story.insert(cover_break, NextPageTemplate("content"))

        doc.build(story)

    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--figures-dir",
        type=Path,
        default=DEFAULT_FIGURES,
        help="Directory containing the ten approved PNG figures.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Destination PDF path.",
    )
    args = parser.parse_args()

    if not args.figures_dir.is_dir():
        print(f"Figures directory not found: {args.figures_dir}", file=sys.stderr)
        return 2
    missing = [
        name
        for name in (
            "a1_field_size_distribution.png",
            "a2_boundary_maps.png",
            "a3_sample_coverage.png",
            "a4_boundary_geometry.png",
            "b1_crop_sequence.png",
            "b2_crop_composition.png",
            "b3_rotation_transitions.png",
            "c1_seasonal_climatology.png",
            "c2_growing_season_distributions.png",
            "c3_climate_space.png",
        )
        if not (args.figures_dir / name).is_file()
    ]
    if missing:
        print(f"Missing approved figures: {', '.join(missing)}", file=sys.stderr)
        return 2

    output = build(args.figures_dir, args.output)
    size_kb = output.stat().st_size / 1024
    print(f"wrote {output} ({size_kb:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
