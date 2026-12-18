"""Build presentation/VehicleGPT.pptx — the same 12 slides as index.html.

Run from the project root:  python presentation/build_pptx.py
Requires python-pptx (already used by this repo's tooling).
"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Inches, Pt

# --------------------------------------------------------------------- palette
BG = RGBColor(0x07, 0x0B, 0x14)
PANEL = RGBColor(0x11, 0x1A, 0x2C)
PANEL_DEEP = RGBColor(0x0C, 0x13, 0x22)
CODE_BG = RGBColor(0x08, 0x0D, 0x18)
LINE = RGBColor(0x22, 0x30, 0x49)
TEXT = RGBColor(0xE8, 0xEE, 0xFC)
MUTED = RGBColor(0x93, 0xA3, 0xBF)
DIM = RGBColor(0x6B, 0x7C, 0x99)
CYAN = RGBColor(0x38, 0xBD, 0xF8)
CYAN_TXT = RGBColor(0xBA, 0xE6, 0xFD)
CYAN_SOFT = RGBColor(0x7D, 0xD3, 0xFC)
VIOLET = RGBColor(0xA7, 0x8B, 0xFA)
VIOLET_TXT = RGBColor(0xDD, 0xD6, 0xFE)
GREEN = RGBColor(0x34, 0xD3, 0x99)
GREEN_TXT = RGBColor(0xA7, 0xF3, 0xD0)
AMBER = RGBColor(0xFB, 0xBF, 0x24)
AMBER_TXT = RGBColor(0xFD, 0xE6, 0x8A)
ROSE = RGBColor(0xFB, 0x71, 0x85)
ROSE_TXT = RGBColor(0xFE, 0xCD, 0xD3)
CODE_TXT = RGBColor(0xB9, 0xCB, 0xE6)
CODE_COMMENT = RGBColor(0x5B, 0x6B, 0x85)
CODE_KEY = RGBColor(0xC4, 0xB5, 0xFD)
CODE_STR = RGBColor(0x86, 0xEF, 0xAC)
CODE_NUM = RGBColor(0xFC, 0xD3, 0x4D)

SANS = "Segoe UI"
MONO = "Consolas"

MARG = 0.62
CW = 13.333 - 2 * MARG


# ------------------------------------------------------------------- primitives
def R(text, size=9.0, color=MUTED, bold=False, font=SANS, italic=False, spc=None):
    return {
        "text": text,
        "size": size,
        "color": color,
        "bold": bold,
        "font": font,
        "italic": italic,
        "spc": spc,
    }


def P(*runs, align=PP_ALIGN.LEFT, after=0.0, before=0.0, line=None):
    return {
        "runs": list(runs),
        "align": align,
        "after": after,
        "before": before,
        "line": line,
    }


def txt(slide, x, y, w, h, paras, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    for i, spec in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = spec["align"]
        p.space_after = Pt(spec["after"])
        p.space_before = Pt(spec["before"])
        if spec["line"]:
            p.line_spacing = spec["line"]
        for rs in spec["runs"]:
            run = p.add_run()
            run.text = rs["text"]
            font = run.font
            font.name = rs["font"]
            font.size = Pt(rs["size"])
            font.bold = rs["bold"]
            font.italic = rs["italic"]
            font.color.rgb = rs["color"]
            if rs["spc"] is not None:
                run._r.get_or_add_rPr().set("spc", str(int(rs["spc"] * 100)))
    return box


def grad(shape, c1, c2, angle=45):
    fill = shape.fill
    fill.gradient()
    stops = list(fill.gradient_stops)
    if stops:
        stops[0].color.rgb = c1
        stops[-1].color.rgb = c2
        for mid in stops[1:-1]:
            mid.color.rgb = c1
    try:
        fill.gradient_angle = angle
    except (TypeError, ValueError):
        pass


def panel(slide, x, y, w, h, fill=PANEL, line=LINE, radius=0.06, line_w=0.75,
          shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            s.adjustments[0] = radius / max(min(w, h), 0.01)
        except (IndexError, ValueError):
            pass
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(line_w)
    return s


def hairline(slide, x, y, w, color=LINE, weight=0.008):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                               Inches(w), Inches(weight))
    s.shadow.inherit = False
    s.fill.solid()
    s.fill.fore_color.rgb = color
    s.line.fill.background()
    return s


def card(slide, x, y, w, h, title=None, body=(), *, fill=PANEL, border=LINE,
         title_color=TEXT, title_size=10.5, body_size=8.6, body_color=MUTED,
         mono_title=False, pad=0.15, line=1.22, title_after=3, anchor=MSO_ANCHOR.TOP):
    panel(slide, x, y, w, h, fill=fill, line=border)
    paras = []
    if title:
        paras.append(
            P(R(title, size=title_size, color=title_color, bold=True,
                font=MONO if mono_title else SANS), after=title_after)
        )
    for item in body:
        if isinstance(item, str):
            paras.append(P(R(item, size=body_size, color=body_color), line=line, after=2))
        else:
            paras.append(item)
    txt(slide, x + pad, y + pad - 0.02, w - 2 * pad, h - 2 * pad, paras, anchor=anchor)


def code_panel(slide, x, y, w, h, lines, size=8.0, pad=0.14):
    panel(slide, x, y, w, h, fill=CODE_BG, line=LINE)
    paras = []
    for entry in lines:
        if isinstance(entry, str):
            entry = [(entry, CODE_TXT)]
        runs = [R(t, size=size, color=c, font=MONO) for t, c in entry]
        paras.append(P(*runs, after=0, line=1.0))
    txt(slide, x + pad, y + pad - 0.03, w - 2 * pad, h - 2 * pad, paras)


def header(slide, num, label, main, thin, lede=None):
    txt(slide, MARG, 0.42, CW, 0.22,
        [P(R(f"{num}   {label.upper()}", size=8.6, color=CYAN, bold=True, spc=1.8))])
    txt(slide, MARG, 0.60, CW, 0.56,
        [P(R(main, size=27, color=TEXT, bold=True), R(thin, size=27, color=MUTED))])
    if lede:
        txt(slide, MARG, 1.24, CW - 0.3, 0.48,
            [P(R(lede, size=10.8, color=MUTED), line=1.35)])


def footer(slide, section, page, total=12):
    hairline(slide, MARG, 6.98, CW)
    txt(slide, MARG, 7.07, 6.0, 0.24,
        [P(R("VehicleGPT", size=8, color=MUTED, bold=True),
           R(f"   ·   {section}", size=8, color=DIM))])
    txt(slide, 13.333 - MARG - 2.0, 7.07, 2.0, 0.24,
        [P(R(f"{page:02d} / {total:02d}", size=8, color=DIM, font=MONO),
           align=PP_ALIGN.RIGHT)])


def chrome(slide):
    """Dark canvas plus the cyan→violet accent rule used on every slide."""
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = BG
    for x, w, color in ((0, 7.2, CYAN), (7.2, 2.6, VIOLET)):
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(0),
                                     Inches(w), Inches(0.045))
        bar.shadow.inherit = False
        bar.fill.solid()
        bar.fill.fore_color.rgb = color
        bar.line.fill.background()


def new_slide(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    chrome(slide)
    return slide


def stat(slide, x, y, w, h, value, unit, label, color=CYAN, value_size=19):
    panel(slide, x, y, w, h, fill=PANEL_DEEP, line=LINE)
    txt(slide, x + 0.18, y + 0.13, w - 0.36, h - 0.24,
        [P(R(value, size=value_size, color=color, bold=True, font=MONO),
           R(f" {unit}" if unit else "", size=8.5, color=MUTED)),
         P(R(label.upper(), size=7.2, color=DIM, spc=1.1), before=3)])


def pill(slide, x, y, w, h, text, *, color=CYAN_TXT, border=RGBColor(0x1E, 0x53, 0x6E),
         fill=RGBColor(0x0C, 0x1E, 0x2C), size=8.2):
    panel(slide, x, y, w, h, fill=fill, line=border, radius=h / 2)
    txt(slide, x, y, w, h,
        [P(R(text, size=size, color=color, bold=True), align=PP_ALIGN.CENTER)],
        anchor=MSO_ANCHOR.MIDDLE)


# ------------------------------------------------------------------------ slides
def slide_title(prs, page):
    s = new_slide(prs)

    grad(panel(s, 0.72, 0.88, 0.56, 0.56, fill=CYAN, line=None, radius=0.14),
         CYAN, VIOLET, 135)
    # stylised car mark
    panel(s, 0.80, 1.11, 0.40, 0.13, fill=RGBColor(0xFF, 0xFF, 0xFF), line=None, radius=0.03)
    panel(s, 0.86, 1.04, 0.26, 0.09, fill=RGBColor(0xFF, 0xFF, 0xFF), line=None, radius=0.03)
    for wx in (0.855, 1.045):
        panel(s, wx, 1.215, 0.085, 0.085, fill=RGBColor(0xFF, 0xFF, 0xFF), line=None,
              radius=0.05, shape=MSO_SHAPE.OVAL)

    txt(s, 1.46, 0.93, 3.0, 0.28,
        [P(R("VEHICLEGPT", size=9.5, color=MUTED, bold=True, spc=3.4))])
    pill(s, 4.42, 0.92, 0.86, 0.30, "v0.2.0", color=MUTED,
         border=RGBColor(0x2A, 0x37, 0x4E), fill=RGBColor(0x0E, 0x15, 0x22), size=7.8)

    txt(s, 0.72, 1.86, 11.9, 1.75,
        [P(R("Ask your fleet.", size=42, color=TEXT, bold=True), line=0.98),
         P(R("Get answers you can check.", size=42, color=RGBColor(0xA5, 0xD8, 0xFF),
             bold=True), line=0.98)])

    txt(s, 0.72, 3.66, 8.9, 1.05,
        [P(R("A local, offline-first vehicle telemetry assistant — natural-language questions over ", size=13.5, color=RGBColor(0xC7, 0xD5, 0xEC)),
           R("157,013 simulated SUMO driving records", size=13.5, color=TEXT, bold=True),
           R(", answered by a validated plan pipeline on FastAPI, React and SQLite.", size=13.5, color=RGBColor(0xC7, 0xD5, 0xEC)),
           line=1.32)])

    tags = [("FastAPI + Pydantic", 1.66), ("React 19 + Vite", 1.48),
            ("SQLite · read-only", 1.68), ("Eclipse SUMO", 1.33), ("70 tests", 1.04)]
    tx = 0.72
    for label, width in tags:
        pill(s, tx, 4.98, width, 0.34, label)
        tx += width + 0.13

    panel(s, 0.72, 5.96, 0.028, 0.62, fill=AMBER, line=None, radius=0.0,
          shape=MSO_SHAPE.RECTANGLE)
    txt(s, 0.90, 5.90, 7.9, 1.0,
        [P(R("Honesty note: ", size=9.2, color=AMBER_TXT, bold=True),
           R("all telemetry in this project is simulated Eclipse SUMO traffic data — not real "
             "CAN bus, ECU or camera data. Every answer says so. No model runs by default and "
             "the app makes no network calls.", size=9.2, color=MUTED), line=1.35)])

    txt(s, 9.4, 5.92, 3.2, 0.9,
        [P(R("Localhost only · no cloud", size=8.6, color=DIM), align=PP_ALIGN.RIGHT),
         P(R("Project presentation · 12 slides", size=8.6, color=DIM),
           align=PP_ALIGN.RIGHT, before=3)])


def slide_problem(prs, page):
    s = new_slide(prs)
    header(s, "01", "The problem", "Telemetry is plentiful. ", "Answers are not.",
           "Driving data sits in tables of hundreds of thousands of rows. The people who need it — "
           "engineers, analysts, fleet operators — should not have to write SQL to ask what "
           "happened on a road, or which vehicle braked hardest.")

    cards = [
        ("Ask in plain language",
         "“Which vehicle was the fastest, and what speed did it reach?” should work without "
         "knowing a schema, a table name or a query language."),
        ("Never invent a number",
         "A siloed SQL assistant is easy; a trustworthy one is not. Every figure must come from a "
         "retrieved row, with the query evidence attached."),
        ("Run on the machine",
         "No cloud services, no API keys, no data leaving localhost. One Python process, one Vite "
         "dev server, one SQLite file."),
    ]
    for i, (title, body) in enumerate(cards):
        card(s, MARG + i * 4.12, 2.30, 3.85, 1.74, title, [body],
             border=RGBColor(0x1D, 0x47, 0x5E), title_color=CYAN_TXT, body_size=9.2,
             anchor=MSO_ANCHOR.MIDDLE)

    panel(s, MARG, 4.36, CW, 1.15, fill=RGBColor(0x14, 0x12, 0x0C),
          line=RGBColor(0x4A, 0x3A, 0x18))
    pill(s, MARG + 0.22, 4.65, 0.92, 0.34, "Scope", color=AMBER_TXT,
         border=RGBColor(0x5C, 0x45, 0x18), fill=RGBColor(0x1C, 0x17, 0x0B), size=8.4)
    txt(s, MARG + 1.35, 4.56, CW - 1.6, 0.85,
        [P(R("This is deliberately ", size=9.6, color=RGBColor(0xD8, 0xE3, 0xF3)),
           R("not", size=9.6, color=TEXT, bold=True),
           R(" a real vehicle product: the dataset is SUMO-simulated, the “CAN bus” is a "
             "simulator, and the assistant is honest about both. The interesting engineering is "
             "the ", size=9.6, color=RGBColor(0xD8, 0xE3, 0xF3)),
           R("grounding layer", size=9.6, color=TEXT, italic=True),
           R(" between language and SQLite.", size=9.6, color=RGBColor(0xD8, 0xE3, 0xF3)),
           line=1.35)])
    footer(s, "The problem", page)


def slide_data(prs, page):
    s = new_slide(prs)
    header(s, "02", "Data foundation", "From a SUMO city to ", "157k queryable rows",
           "A seeded Eclipse SUMO scenario produces per-vehicle samples; a one-time importer "
           "loads them into SQLite. The backend only ever reads that database.")

    stats = [("157,013", "", "Telemetry records", CYAN_SOFT),
             ("300", "", "Simulated vehicles", VIOLET_TXT),
             ("5.26", "km/h", "Average speed", GREEN_TXT),
             ("62.22", "km/h", "Maximum speed", AMBER_TXT)]
    for i, (v, u, label, color) in enumerate(stats):
        stat(s, MARG + i * 3.06, 2.16, 2.93, 0.98, v, u, label, color)

    code_panel(s, MARG, 3.42, 4.75, 2.0, [
        [("# simulator/ → data/ → SQLite", CODE_COMMENT)],
        [("city.net.xml".ljust(22), CODE_STR), ("road network", CODE_COMMENT)],
        [("traffic.rou.xml".ljust(22), CODE_STR), ("routes + flows", CODE_COMMENT)],
        [("vehicle.sumocfg".ljust(22), CODE_STR), ("run config", CODE_COMMENT)],
        [("collect_telemetry.py".ljust(22), CODE_STR), ("sample", CODE_COMMENT)],
        "        │",
        "        ▼",
        [("vehicle_telemetry.csv", CODE_STR)],
        [("        │  ", CODE_COMMENT), ("import_telemetry.py", CODE_COMMENT)],
        "        ▼",
        [("data/vehiclegpt.db", CODE_STR)],
    ])

    card(s, 5.55, 3.42, 7.16, 1.06, "telemetry",
         ["vehicle_id · time_seconds · speed_kmh · acceleration_mps2 · road_id · lane_id",
          "One row per vehicle per simulation step — the source of every number the assistant reports."],
         mono_title=True, title_color=CYAN_SOFT, title_size=9.4)
    card(s, 5.55, 4.58, 3.53, 0.84, "chat_history", ["Persisted Q&A + mode"],
         mono_title=True, title_color=VIOLET_TXT, title_size=8.8)
    card(s, 9.18, 4.58, 3.53, 0.84, "conversation_state", ["Follow-up context per id"],
         mono_title=True, title_color=VIOLET_TXT, title_size=8.8)

    txt(s, MARG, 5.62, CW, 0.3,
        [P(R("Simulated time span is stored in simulation seconds, never presented as wall-clock time.",
             size=8.4, color=DIM, font=MONO))])
    footer(s, "Data", page)


def slide_architecture(prs, page):
    s = new_slide(prs)
    header(s, "03", "Architecture", "Three processes, ", "one honest pipeline",
           "A React SPA, a FastAPI backend on 127.0.0.1:8000, and a SQLite file. "
           "No Docker, no PostgreSQL, no Redis, no cloud.")

    def box(y, title, sub, meta, border):
        h = 0.78
        panel(s, MARG, y, CW, h, fill=RGBColor(0x0F, 0x18, 0x2A), line=border)
        txt(s, MARG + 0.2, y + 0.11, 8.6, h - 0.16,
            [P(R(title, size=11.2, color=TEXT, bold=True)),
             P(R(sub, size=8.4, color=DIM), before=2)])
        txt(s, 10.2, y + 0.26, 2.25, 0.25,
            [P(R(meta, size=8.2, color=MUTED, font=MONO), align=PP_ALIGN.RIGHT)])

    def arrow(y, label):
        txt(s, MARG, y, CW, 0.24,
            [P(R("▼  ", size=8, color=CYAN), R(label, size=7.8, color=DIM, font=MONO),
               align=PP_ALIGN.CENTER)])

    box(2.06, "Browser — React 19 + Vite",
        "Chat window · stats cards · vehicle explorer · SVG time-series charts",
        "http://localhost:5173", RGBColor(0x1D, 0x47, 0x5E))
    arrow(2.86, "fetch() · JSON · CORS pinned to the two Vite origins")
    box(3.12, "FastAPI application — app.py",
        "Request handling, Pydantic validation, error mapping (422 / 404 / 503)",
        "127.0.0.1:8000", RGBColor(0x3B, 0x2F, 0x5C))
    arrow(3.92, "in-process Python modules")

    services = [
        ("assistant_service", "pipeline glue, context, history"),
        ("planner", "NL → validated plan (20 intents)"),
        ("plan_executor", "the only place plans become SQL"),
        ("telemetry_service", "read-only access, PRAGMA query_only"),
    ]
    for i, (name, sub) in enumerate(services):
        x = MARG + i * 3.05
        panel(s, x, 4.18, 2.94, 0.88, fill=RGBColor(0x0A, 0x10, 0x1D), line=LINE)
        txt(s, x + 0.14, 4.30, 2.66, 0.8,
            [P(R(name, size=9.4, color=RGBColor(0xCF, 0xE0, 0xF5), bold=True, font=MONO)),
             P(R(sub, size=7.6, color=DIM, font=MONO), before=3, line=1.2)])

    arrow(5.14, "parameterized SQL, aggregated inside the engine")
    box(5.40, "SQLite — data/vehiclegpt.db",
        "telemetry (157,013 rows) · chat_history · conversation_state · signal/event tables",
        "never written by the app", RGBColor(0x1C, 0x4A, 0x3A))
    footer(s, "Architecture", page)


def slide_pipeline(prs, page):
    s = new_slide(prs)
    header(s, "04", "How an answer is made", "Language in. ", "A validated plan, then SQL.",
           "Five steps, every one of them bounded. The model — when one is configured — never "
           "touches the database directly.")

    steps = [
        ("STEP 01", "Resolve context",
         "Bounded per conversation_id: “its” resolves to the last vehicle named.",
         "ambiguous → clarifying question"),
        ("STEP 02", "Interpret",
         "Question becomes a structured plan: intent, vehicle ids, metric, threshold, time.",
         "deterministic planner or optional LLM"),
        ("STEP 03", "Validate",
         "Every field checked against an allowlist before anything executes.",
         "plan_is_valid() → discard if unknown"),
        ("STEP 04", "Execute",
         "Parameterized SQL in the app, aggregated in SQLite on a read-only connection.",
         "no whole-table loads into memory"),
        ("STEP 05", "Answer",
         "Text built only from retrieved rows, returned with evidence.",
         "optional rephrase must keep all numbers"),
    ]
    for i, (no, title, body, guard) in enumerate(steps):
        x = MARG + i * 2.45
        panel(s, x, 2.02, 2.26, 1.88, fill=RGBColor(0x0F, 0x17, 0x28), line=LINE)
        txt(s, x + 0.14, 2.12, 1.98, 1.66,
            [P(R(no, size=7.2, color=CYAN, font=MONO, spc=1.3), after=5),
             P(R(title, size=10, color=TEXT, bold=True), after=4),
             P(R(body, size=7.9, color=MUTED), line=1.25, after=6),
             P(R("─" * 22, size=6, color=RGBColor(0x1D, 0x47, 0x5E)), after=4),
             P(R(guard, size=7.0, color=RGBColor(0x9F, 0xD8, 0xF5), font=MONO), line=1.2)])

    code_panel(s, MARG, 4.15, 6.2, 1.9, [
        [("// a validated plan — the only input SQL sees", CODE_COMMENT)],
        "{",
        [('  "intent"', CODE_KEY), (": ", CODE_TXT), ('"compare_vehicle_speeds"', CODE_STR), (",", CODE_TXT)],
        [('  "vehicle_ids"', CODE_KEY), (": [", CODE_TXT), ('"1"', CODE_STR), (", ", CODE_TXT), ('"2"', CODE_STR), ("],", CODE_TXT)],
        [('  "metric"', CODE_KEY), (": ", CODE_TXT), ('"average_speed"', CODE_STR), (",", CODE_TXT)],
        [('  "threshold_kmh"', CODE_KEY), (": ", CODE_TXT), ("null", CODE_NUM), (",", CODE_TXT)],
        [('  "direction"', CODE_KEY), (": ", CODE_TXT), ("null", CODE_NUM), (",", CODE_TXT)],
        [('  "aggregate_scope"', CODE_KEY), (": ", CODE_TXT), ("null", CODE_NUM)],
        "}",
    ], size=7.8)

    panel(s, 7.0, 4.15, 5.71, 1.9, fill=PANEL, line=LINE)
    txt(s, 7.18, 4.30, 5.35, 1.62,
        [P(R("When nothing matches", size=10.5, color=AMBER_TXT, bold=True), after=6),
         P(R("The planner falls back to the preserved rule engine; if that fails too, the user "
             "gets a clear “I cannot answer that yet” — not a fluent guess.",
             size=8.8, color=MUTED), line=1.3, after=10),
         P(R('mode: "rule_based" · evidence: {...} · clarification: false',
             size=7.6, color=DIM, font=MONO))])
    footer(s, "Pipeline", page)


def slide_trust(prs, page):
    s = new_slide(prs)
    header(s, "05", "Trust by design", "Four walls between a question ",
           "and a wrong number")

    walls = [
        ("01", "Allowlist, not free-form SQL",
         "The plan vocabulary is fixed: 20 intents, ≤ 10 vehicle ids, four metrics, thresholds "
         "0–300 km/h, limits 1–100. Anything else is rejected before execution — regex or model alike."),
        ("02", "SQL lives in the application",
         "plan_executor.py is the only module that turns plans into SQL. Statements are fully "
         "parameterized; plan values arrive as bound parameters, never string interpolation."),
        ("03", "The connection cannot write",
         "Every read goes through read_connection(), which opens with PRAGMA query_only = ON. "
         "The telemetry table is never modified, and startup never recreates it."),
        ("04", "Numbers must survive rephrasing",
         "A model rewrite is accepted only when every numeric literal in it already exists in the "
         "grounded text. Otherwise the original is used unchanged."),
    ]
    for i, (no, title, body) in enumerate(walls):
        y = 1.58 + i * 1.28
        panel(s, MARG, y, 6.55, 1.15, fill=PANEL, line=LINE)
        txt(s, MARG + 0.16, y + 0.11, 0.42, 0.3,
            [P(R(no, size=9.6, color=CYAN, bold=True, font=MONO))])
        txt(s, MARG + 0.62, y + 0.10, 5.76, 0.95,
            [P(R(title, size=10.2, color=TEXT, bold=True), after=4),
             P(R(body, size=8.2, color=MUTED), line=1.24)])

    panel(s, 7.4, 1.58, 5.31, 2.4, fill=PANEL, line=LINE)
    txt(s, 7.56, 1.70, 4.99, 0.26,
        [P(R("What the user actually gets back", size=10.2, color=TEXT, bold=True))])
    code_panel(s, 7.56, 2.04, 4.99, 1.80, [
        [("// POST /api/ask", CODE_COMMENT)],
        "{",
        [('  "answer"', CODE_KEY), (": ", CODE_TXT), ('"Vehicle 1: average 39.18 km/h …"', CODE_STR), (",", CODE_TXT)],
        [('  "source"', CODE_KEY), (": ", CODE_TXT), ('"sqlite_telemetry"', CODE_STR), (",", CODE_TXT)],
        [('  "mode"', CODE_KEY), (": ", CODE_TXT), ('"rule_based"', CODE_STR), (",", CODE_TXT)],
        [('  "success"', CODE_KEY), (": ", CODE_TXT), ("true", CODE_NUM), (",", CODE_TXT)],
        [('  "evidence"', CODE_KEY), (": {", CODE_TXT)],
        [('    "plan"', CODE_KEY), (": ", CODE_TXT), ('"intent=compare_vehicle_speeds; …"', CODE_STR), (",", CODE_TXT)],
        [('    "row_count"', CODE_KEY), (": ", CODE_TXT), ("2", CODE_NUM)],
        "  },",
        [('  "clarification"', CODE_KEY), (": ", CODE_TXT), ("false", CODE_NUM)],
        "}",
    ], size=7.2)

    panel(s, 7.4, 4.12, 5.31, 2.45, fill=RGBColor(0x0A, 0x1A, 0x17),
          line=RGBColor(0x1F, 0x5C, 0x4A))
    txt(s, 7.56, 4.26, 4.99, 2.15,
        [P(R("Failures are explicit", size=10.2, color=GREEN_TXT, bold=True), after=8),
         P(R("→  Missing database → ", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC)),
           R("503", size=8.4, color=TEXT, bold=True),
           R(", health shows ", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC)),
           R("degraded", size=8.4, color=TEXT, bold=True), after=6),
         P(R("→  Unknown vehicle → 404", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC)), after=6),
         P(R("→  Bad input → 422, with a reason", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC)))],
        anchor=MSO_ANCHOR.MIDDLE)
    footer(s, "Guardrails", page)


def slide_intents(prs, page):
    s = new_slide(prs)
    header(s, "06", "Language coverage", "Broad phrasing, ",
           "finite and auditable vocabulary")

    cards = [
        ("Fleet & dataset",
         "How many vehicles · total records · dataset overview · avg/min/max speed · "
         "max − average difference · acceleration summary."),
        ("Extremes & per vehicle",
         "Fastest / slowest vehicle · “tell me about vehicle 1” · a vehicle’s average, min or "
         "max · records per vehicle · speed at a simulation time."),
        ("Comparison & thresholds",
         "Compare vehicles 1 and 2 · which vehicles exceeded 30 km/h · how many fell below a "
         "threshold · difference between two averages."),
        ("Driving behaviour",
         "Stop-start analysis · hard-braking share · acceleration vs deceleration averages · "
         "vehicle behaviour overview."),
        ("Traffic & roads",
         "Congestion overview with observed facts vs. labelled interpretation · slowest roads · "
         "roads with the highest share of sub-5 km/h records."),
        ("Follow-ups",
         "“Which vehicle was fastest?” → “What was its average speed?” Scoped to one "
         "conversation id; ambiguity asks which vehicle is meant."),
    ]
    for i, (title, body) in enumerate(cards):
        col, row = i % 3, i // 3
        card(s, MARG + col * 4.12, 1.58 + row * 1.42, 3.85, 1.30, title, [body],
             body_size=8.6)

    code_panel(s, MARG, 4.55, CW, 1.55, [
        [("# same intent, different phrasings — all map to one validated plan", CODE_COMMENT)],
        [('"How many vehicles were observed?"', CODE_STR)],
        [('"Vehicle count?"', CODE_STR)],
        [('"Can you tell me the average speed across all recorded vehicles?"', CODE_STR)],
        [('"Which vehicle was the fastest/slowest and what speed did it reach?"', CODE_STR)],
        [('"Which vehicles exceeded 30 km/h?"', CODE_STR), ("   → threshold + direction", CODE_COMMENT)],
        [('"What does the recorded acceleration tell us?"', CODE_STR)],
    ], size=8.0)
    footer(s, "Intents", page)


def slide_model(prs, page):
    s = new_slide(prs)
    header(s, "07", "Model strategy", "Optional intelligence, ", "non-optional guardrails",
           "The assistant runs fully offline by default. A model is a swappable interpretation "
           "layer — never the source of truth.")

    panel(s, MARG, 2.0, 5.95, 1.15, fill=RGBColor(0x0C, 0x13, 0x22), line=LINE)
    txt(s, MARG + 0.16, 2.11, 5.63, 0.95,
        [P(R('mode: "rule_based"', size=9.2, color=CYAN_SOFT, bold=True, font=MONO), after=4),
         P(R("Default. Deterministic planner maps questions to intents with regex and allowlists. "
             "No endpoint configured, no API key, no network request.", size=8.4, color=MUTED),
           line=1.25)])

    panel(s, 6.98, 2.0, 5.95, 1.15, fill=RGBColor(0x0C, 0x13, 0x22), line=LINE)
    txt(s, 7.14, 2.11, 5.63, 0.95,
        [P(R('mode: "llm_grounded"', size=9.2, color=VIOLET_TXT, bold=True, font=MONO), after=4),
         P(R("Enabled only by setting VHGPT_LLM_BASE_URL + _API_KEY + _MODEL. Speaks the "
             "OpenAI-compatible chat-completions protocol, so a local llama.cpp runtime works offline.",
             size=8.4, color=MUTED), line=1.25)])

    panel(s, MARG, 3.32, 5.95, 1.70, fill=PANEL, line=RGBColor(0x1F, 0x5C, 0x4A))
    txt(s, MARG + 0.16, 3.44, 5.63, 1.50,
        [P(R("The model may", size=10.2, color=GREEN_TXT, bold=True), after=7),
         P(R("✓  ", size=8.4, color=GREEN, bold=True),
           R("Choose one allowlisted intent and fill in its parameters", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC), bold=True), after=1),
         P(R("    then the plan is re-validated exactly like a deterministic one", size=7.6, color=DIM), after=8),
         P(R("✓  ", size=8.4, color=GREEN, bold=True),
           R("Rephrase an already-grounded answer", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC), bold=True), after=1),
         P(R("    accepted only if all numbers already exist in the grounded text", size=7.6, color=DIM))])

    panel(s, 6.98, 3.32, 5.95, 1.70, fill=PANEL, line=RGBColor(0x5C, 0x25, 0x33))
    txt(s, 7.14, 3.44, 5.63, 1.50,
        [P(R("The model may never", size=10.2, color=ROSE_TXT, bold=True), after=7),
         P(R("✕  ", size=8.4, color=ROSE, bold=True),
           R("Execute or author SQL", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC), bold=True), after=1),
         P(R("    statements exist only in the application", size=7.6, color=DIM), after=6),
         P(R("✕  ", size=8.4, color=ROSE, bold=True),
           R("Write to the database", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC), bold=True), after=1),
         P(R("    and the read path is query-only at the engine level", size=7.6, color=DIM), after=6),
         P(R("✕  ", size=8.4, color=ROSE, bold=True),
           R("Introduce a number of its own", size=8.4, color=RGBColor(0xCB, 0xD8, 0xEC), bold=True), after=1),
         P(R("    provider failure degrades to the deterministic pipeline", size=7.6, color=DIM))])

    code_panel(s, MARG, 5.18, CW, 1.20, [
        [("# the activation point is real — and off unless you configure it", CODE_COMMENT)],
        [("set ", CODE_TXT), ("VHGPT_LLM_BASE_URL", CODE_KEY), ("=http://127.0.0.1:8080/v1", CODE_STR)],
        [("set ", CODE_TXT), ("VHGPT_LLM_API_KEY", CODE_KEY), ("=optional-if-local", CODE_STR)],
        [("set ", CODE_TXT), ("VHGPT_LLM_MODEL", CODE_KEY), ("=your-model-id", CODE_STR)],
        [("python -m uvicorn app:app --host 127.0.0.1 --port 8000", CODE_TXT)],
    ], size=7.8)
    footer(s, "Model integration", page)


def slide_frontend(prs, page):
    s = new_slide(prs)
    header(s, "08", "Frontend", "A chat window, ", "and the evidence beside it")

    mx, my, mw, mh = MARG, 1.56, 5.7, 4.95
    panel(s, mx, my, mw, mh, fill=RGBColor(0x09, 0x0E, 0x19), line=LINE, radius=0.09)
    # window bar
    hairline(s, mx, my + 0.32, mw, color=LINE, weight=0.008)
    for i, color in enumerate((ROSE, AMBER, GREEN)):
        dot = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(mx + 0.13 + i * 0.14),
                                 Inches(my + 0.13), Inches(0.065), Inches(0.065))
        dot.shadow.inherit = False
        dot.fill.solid()
        dot.fill.fore_color.rgb = color
        dot.line.fill.background()
    txt(s, mx + 0.62, my + 0.08, 4.9, 0.2,
        [P(R("localhost:5173  ·  Backend connected", size=7.4, color=DIM, font=MONO))])

    mini = [("300", "Vehicles"), ("157k", "Records"), ("5.26", "Avg km/h"), ("62.22", "Max km/h")]
    for i, (value, label) in enumerate(mini):
        bx = mx + 0.15 + i * 1.36
        panel(s, bx, my + 0.42, 1.28, 0.6, fill=RGBColor(0x16, 0x21, 0x3A), line=LINE, radius=0.05)
        txt(s, bx + 0.10, my + 0.48, 1.1, 0.5,
            [P(R(value, size=9.6, color=CYAN_TXT, bold=True, font=MONO)),
             P(R(label.upper(), size=5.8, color=DIM, spc=0.6), before=1)])

    def bubble(y, w, h, user, lines, tag=None):
        bx = mx + mw - 0.15 - w if user else mx + 0.15
        panel(s, bx, y, w, h, fill=RGBColor(0x1E, 0x3A, 0x8A) if user else RGBColor(0x1E, 0x29, 0x3B),
              line=None if user else RGBColor(0x1B, 0x3E, 0x54), radius=0.07)
        txt(s, bx + 0.12, y + 0.08, w - 0.24, h - 0.14,
            [P(R(lines, size=7.6, color=RGBColor(0xE8, 0xF6, 0xFF) if user else RGBColor(0xD5, 0xE3, 0xF5)),
               line=1.25, after=3 if tag else 0)]
            + ([P(R(tag, size=6.2, color=RGBColor(0x7F, 0x93, 0xB3), font=MONO))] if tag else []))

    bubble(my + 1.12, 3.0, 0.40, True, "Which vehicle exceeded 30 km/h?")
    bubble(my + 1.58, 4.45, 0.66, False,
           "214 vehicles recorded a speed above 30 km/h. The highest was vehicle 28 at 62.22 km/h…",
           "sqlite_telemetry · rule_based · 214 rows")
    bubble(my + 2.50, 2.92, 0.40, True, "What was its average speed?")
    bubble(my + 2.96, 3.95, 0.58, False,
           "Vehicle 28: average 41.07 km/h across 612 recorded samples.",
           "resolved from context")

    # sparkline
    pts = [0.42, 0.30, 0.36, 0.18, 0.24, 0.10, 0.15, 0.05, 0.14, 0.02, 0.11, 0.0, 0.09, 0.05]
    base_y = my + 4.10
    left, right = mx + 0.2, mx + mw - 0.2
    step = (right - left) / (len(pts) - 1)
    for i in range(len(pts) - 1):
        x1, y1 = left + i * step, base_y - pts[i] * 0.55
        x2, y2 = left + (i + 1) * step, base_y - pts[i + 1] * 0.55
        conn = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                     Inches(x2), Inches(y2))
        conn.line.color.rgb = CYAN
        conn.line.width = Pt(1.4)
    hairline(s, left, my + 4.18, right - left)

    panel(s, mx + 0.15, my + 4.32, mw - 0.3, 0.42, fill=RGBColor(0x07, 0x0B, 0x14), line=LINE, radius=0.05)
    txt(s, mx + 0.27, my + 4.40, mw - 1.0, 0.26,
        [P(R("Ask about the telemetry…", size=7.4, color=DIM))])
    panel(s, mx + mw - 0.62, my + 4.42, 0.22, 0.22, fill=RGBColor(0x0F, 0x36, 0x4A),
          line=None, radius=0.05)
    txt(s, mx + mw - 0.62, my + 4.42, 0.22, 0.22,
        [P(R("↑", size=7.4, color=CYAN_SOFT), align=PP_ALIGN.CENTER)], anchor=MSO_ANCHOR.MIDDLE)

    right_cards = [
        ("Chat that shows its work",
         "Each answer carries its source, mode and row count; clarifications render as "
         "questions, errors as retryable cards."),
        ("Dashboard context",
         "Stats cards load live from /api/stats; a health probe every 30 s drives the "
         "online/offline badge."),
        ("Vehicle explorer",
         "Paginated table of 300 vehicles, drill-down detail, and hand-built SVG charts for "
         "speed and acceleration over simulation time."),
        ("Session, not surveillance",
         "Chat lives in sessionStorage; server-side history and conversation context stay in "
         "the local SQLite file."),
    ]
    for i, (title, body) in enumerate(right_cards):
        card(s, 6.55, 1.56 + i * 1.22, 6.16, 1.02, title, [body], body_size=8.4,
             anchor=MSO_ANCHOR.MIDDLE)
    footer(s, "Interface", page)


def slide_api(prs, page):
    s = new_slide(prs)
    header(s, "09", "API surface", "Small API, ", "Pydantic-typed end to end")

    rows = [
        ("GET", "/health", "Backend + DB probe, counts, degraded state", CYAN),
        ("GET", "/api/stats", "Records, vehicles, speed range, time span", CYAN),
        ("GET", "/api/vehicles", "Paginated list with per-vehicle stats", CYAN),
        ("GET", "/api/vehicles/{id}", "Detail stats; 404 when unknown", CYAN),
        ("GET", "/api/vehicles/{id}/timeseries", "Recorded samples for charts", CYAN),
        ("POST", "/api/ask", "Structured grounded answer", GREEN),
        ("POST", "/ask", "Backward-compatible alias", GREEN),
        ("GET", "/api/history", "Persisted Q&A, optional id filter", CYAN),
        ("DELETE", "/api/history", "Clear persisted history", ROSE),
        ("POST", "/api/ingest", "Validated batch of signals / events", GREEN),
    ]
    tx, ty, tw = MARG, 1.56, 7.15
    panel(s, tx, ty, tw, 4.42, fill=PANEL, line=LINE)
    txt(s, tx + 0.16, ty + 0.12, 0.8, 0.2, [P(R("METHOD", size=6.6, color=DIM, bold=True, spc=1.1))])
    txt(s, tx + 1.02, ty + 0.12, 2.4, 0.2, [P(R("PATH", size=6.6, color=DIM, bold=True, spc=1.1))])
    txt(s, tx + 3.62, ty + 0.12, 3.4, 0.2, [P(R("PURPOSE", size=6.6, color=DIM, bold=True, spc=1.1))])
    hairline(s, tx + 0.16, ty + 0.36, tw - 0.32)

    for i, (method, path, purpose, color) in enumerate(rows):
        y = ty + 0.44 + i * 0.40
        if i:
            hairline(s, tx + 0.16, y - 0.04, tw - 0.32, color=RGBColor(0x1A, 0x25, 0x39))
        txt(s, tx + 0.16, y + 0.02, 0.8, 0.22,
            [P(R(method, size=6.4, color=color, bold=True, font=MONO))])
        txt(s, tx + 1.02, y + 0.015, 2.6, 0.24,
            [P(R(path, size=7.6, color=CYAN_TXT, font=MONO))])
        txt(s, tx + 3.62, y + 0.02, 3.4, 0.24,
            [P(R(purpose, size=7.6, color=RGBColor(0xCB, 0xD8, 0xEC)))])

    code_panel(s, 8.0, 1.56, 4.71, 1.40, [
        [("# ask with follow-up context", CODE_COMMENT)],
        [("curl -X POST http://127.0.0.1:8000/api/ask \\", CODE_TXT)],
        [('  -H "Content-Type: application/json" \\', CODE_STR)],
        [('  -d \'{"question": "Compare the', CODE_STR)],
        [('         average speeds of vehicles 1 and 2.",', CODE_STR)],
        [('         "conversation_id": "demo-1"}\'', CODE_STR)],
    ], size=7.0)

    card(s, 8.0, 3.12, 4.71, 1.38, "Contracts, not vibes",
         ["Pydantic models bound every request and response: question 1–500 chars, "
          "conversation ids to 64 safe characters, pages bounded, batch size capped.",
          "Errors are mapped centrally: data-layer failures never leak stack traces."],
         body_size=8.0, anchor=MSO_ANCHOR.MIDDLE)
    card(s, 8.0, 4.62, 4.71, 1.36, "Security posture",
         ["Binds 127.0.0.1 only, CORS restricted to the two Vite origins, no credentials, "
          "no auth — appropriate for a local tool, documented as such."],
         body_size=8.0, border=RGBColor(0x1D, 0x47, 0x5E), anchor=MSO_ANCHOR.MIDDLE)
    footer(s, "API", page)


def slide_ingest(prs, page):
    s = new_slide(prs)
    header(s, "10", "Beyond simulation", "An ingestion path ", "toward real vehicles",
           "The dataset is simulated, but the plumbing for live signals is already built: "
           "validate → normalize → transact → de-duplicate.")

    card(s, MARG, 2.02, 5.95, 1.38, "POST /api/ingest",
         ["Batches up to 500 records. Each must be a signal (vehicle, signal name, numeric "
          "finite value, unit, quality, source) or an event (type, severity, details).",
          "Timestamps must be ISO-8601 with a timezone; they are normalized to UTC with "
          "millisecond precision."],
         body_size=8.3, anchor=MSO_ANCHOR.MIDDLE)
    card(s, MARG, 3.54, 5.95, 1.32, "Transactional and idempotent",
         ["The whole batch runs in one BEGIN IMMEDIATE transaction: any invalid record rolls "
          "everything back. Signals use INSERT OR IGNORE, so retries do not duplicate data — "
          "the response reports inserted vs. skipped."],
         body_size=8.3, anchor=MSO_ANCHOR.MIDDLE)

    code_panel(s, 6.7, 2.02, 6.01, 1.85, [
        [("# simulator/can_adapter.py — simulated CAN-FD", CODE_COMMENT)],
        [("# not a physical bus: demo IDs and scaling", CODE_COMMENT)],
        [("0x100  vehicle_speed        ", CODE_STR), ("km/h", CODE_COMMENT)],
        [("0x101  engine_rpm           ", CODE_STR), ("rpm", CODE_COMMENT)],
        [("0x102  battery_temperature  ", CODE_STR), ("°C", CODE_COMMENT)],
        [("0x103  accelerator_pedal    ", CODE_STR), ("%", CODE_COMMENT)],
        [("0x104  brake_pressure       ", CODE_STR), ("bar", CODE_COMMENT)],
        "",
        [("python backend/can_adapter.py \\", CODE_TXT)],
        [("  --vehicle-id can_sim_vehicle_01 \\", CODE_TXT)],
        [("  --count 10 --interval-ms 100 --send", CODE_TXT)],
    ], size=7.2)

    panel(s, 6.7, 3.99, 6.01, 1.25, fill=RGBColor(0x12, 0x0F, 0x20),
          line=RGBColor(0x3B, 0x2F, 0x5C))
    txt(s, 6.86, 4.08, 5.69, 1.08,
        [P(R("Why this matters", size=10.2, color=VIOLET_TXT, bold=True), after=5),
         P(R("Swap the simulated frame generator for an OBD-II / CAN interface and the same "
             "endpoint, validation and storage accept real telemetry — the assistant’s schema "
             "and guardrails stay unchanged.", size=8.2, color=MUTED), line=1.25)],
        anchor=MSO_ANCHOR.MIDDLE)

    stats = [("500", "", "Records / batch max"), ("UTC", "", "Timezone enforced"),
             ("1 tx", "", "All-or-nothing"), ("0 dup", "", "Insert or ignore")]
    for i, (v, u, label) in enumerate(stats):
        stat(s, MARG + i * 3.06, 5.45, 2.93, 0.86, v, u, label, CYAN_SOFT, value_size=14)
    footer(s, "Ingestion", page)


def slide_quality(prs, page):
    s = new_slide(prs)
    header(s, "11", "Quality & what’s next", "Verified behaviour, ", "stated limits")

    card(s, MARG, 1.58, 6.05, 1.15, "70 tests, real data",
         ["pytest + FastAPI TestClient exercise health, stats, pagination, vehicle detail, "
          "planner validation, the ask pipeline, history and ingestion — against the actual "
          "157k-row database, not mocks."], body_size=8.2)
    card(s, MARG, 2.88, 6.05, 1.15, "Operational honesty",
         ["Health reports degraded when the DB is missing, the UI distinguishes checking / "
          "online / offline, and retries are offered instead of silent failure."], body_size=8.2)
    card(s, MARG, 4.18, 6.05, 1.15, "Known limits",
         ["Synthetic data only · non-model mode recognises a broad but finite vocabulary · "
          "follow-up context is one vehicle-resolution level · no auth (localhost by design)."],
         body_size=8.2)

    roadmap = [
        ("Real telemetry adapter",
         "Replace the simulated CAN-FD generator with OBD-II / physical CAN hardware feeding /api/ingest."),
        ("Deeper conversation memory",
         "Multi-hop references (“the second one”), comparison follow-ups, per-conversation summaries."),
        ("Semantic interpretation",
         "Optional local model for paraphrase coverage — under the same allowlist and number checks."),
    ]
    for i, (title, body) in enumerate(roadmap):
        y = 1.58 + i * 1.24
        panel(s, 6.95, y + 0.03, 0.022, 0.68, fill=RGBColor(0x1E, 0x5C, 0x7A), line=None,
              shape=MSO_SHAPE.RECTANGLE)
        txt(s, 7.12, y, 5.55, 1.12,
            [P(R(title, size=10.2, color=RGBColor(0xE8, 0xF2, 0xFF), bold=True), after=4),
             P(R(body, size=8.2, color=MUTED), line=1.24)])

    takeaways = [
        ("Grounding beats fluency", "A validated plan and read-only SQL make every number traceable."),
        ("Offline is a feature", "No cloud, no keys, no egress — a full assistant in two local processes."),
        ("Honest by construction", "Synthetic data, disabled model and “cannot answer” are surfaced, not hidden."),
    ]
    for i, (title, body) in enumerate(takeaways):
        x = MARG + i * 4.12
        panel(s, x, 5.58, 3.85, 0.92, fill=RGBColor(0x0B, 0x17, 0x22),
              line=RGBColor(0x1B, 0x3E, 0x52))
        txt(s, x + 0.14, 5.68, 3.57, 0.74,
            [P(R(title, size=9.4, color=CYAN_TXT, bold=True), after=3),
             P(R(body, size=7.8, color=MUTED), line=1.22)])
    footer(s, "Thank you", page)


# ------------------------------------------------------------------------- build
def main():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    builders = [
        slide_title, slide_problem, slide_data, slide_architecture, slide_pipeline,
        slide_trust, slide_intents, slide_model, slide_frontend, slide_api,
        slide_ingest, slide_quality,
    ]
    for page, build in enumerate(builders, start=1):
        build(prs, page)

    out = Path(__file__).with_name("VehicleGPT.pptx")
    prs.save(out)
    print(f"wrote {out} ({out.stat().st_size / 1024:.1f} KB, {len(prs.slides)} slides)")


if __name__ == "__main__":
    main()
