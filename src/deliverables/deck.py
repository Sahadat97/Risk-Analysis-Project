"""10-slide management summary. Charts are native PowerPoint charts built from the module outputs."""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt

from .data import Outputs

INK, ACCENT, ALERT = RGBColor(0x14, 0x2F, 0x3E), RGBColor(0x2F, 0x6F, 0x8F), RGBColor(0xC2, 0x57, 0x1A)
PALE, WHITE, GREY = RGBColor(0xE8, 0xF0, 0xF3), RGBColor(0xFF, 0xFF, 0xFF), RGBColor(0x55, 0x66, 0x6E)


def _text(slide, x, y, w, h, paragraphs, size=15, color=INK, bold=False, anchor=None):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    if anchor:
        tf.vertical_anchor = anchor
    for i, text in enumerate([paragraphs] if isinstance(paragraphs, str) else paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(9)
        run = p.add_run()
        run.text = text
        run.font.size, run.font.bold, run.font.color.rgb = Pt(size), bold, color
    return box


def _slide(prs, title, notes, dark=False):
    s = prs.slides.add_slide(prs.slide_layouts[5])          # "Title Only"
    if dark:
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = INK
    t = s.shapes.title
    t.left, t.top, t.width, t.height = Inches(0.6), Inches(0.35), Inches(12.1), Inches(1.15)
    tf = t.text_frame
    tf.word_wrap = True
    tf.text = title
    p = tf.paragraphs[0]
    p.alignment = 1
    p.runs[0].font.size, p.runs[0].font.bold = Pt(28), True
    p.runs[0].font.color.rgb = WHITE if dark else INK
    s.notes_slide.notes_text_frame.text = notes
    return s


def _card(slide, x, y, w, h, big, label, color=ACCENT):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = PALE
    shape.line.fill.background()
    shape.shadow.inherit = False
    _text(slide, x + 0.2, y + 0.1, w - 0.4, h * 0.52, big, size=36, color=color, bold=True, anchor=MSO_ANCHOR.BOTTOM)
    _text(slide, x + 0.2, y + h * 0.62, w - 0.4, h * 0.36, label, size=14)


def _bars(slide, x, y, w, h, categories, series, title, fmt="0", horizontal=False):
    data = CategoryChartData()
    data.categories = categories
    for name, values in series:
        data.add_series(name, values)
    kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
    chart = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data).chart
    chart.font.size = Pt(12)
    chart.has_title = True
    chart.chart_title.text_frame.text = title
    chart.chart_title.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
    chart.has_legend = len(series) > 1
    if chart.has_legend:
        chart.legend.include_in_layout = False
        chart.legend.position = -4107                        # bottom
    chart.value_axis.has_major_gridlines = False
    chart.value_axis.visible = False
    chart.value_axis.minimum_scale = 0
    if horizontal:
        chart.category_axis.reverse_order = True
    plot = chart.plots[0]
    plot.gap_width = 60
    plot.has_data_labels = True
    plot.data_labels.number_format, plot.data_labels.number_format_is_linked = fmt, False
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    for series_, color in zip(plot.series, (ACCENT, ALERT)):
        series_.format.fill.solid()
        series_.format.fill.fore_color.rgb = color


def build(o: Outputs) -> Path:
    cfg, cur = o.cfg, o.cfg.currency
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    rv, ins = o.metrics["residual_value"], o.metrics["insurance"]
    sim = rv["simulation_main"]
    loss = o.tables["insurance/simulation_summary"].set_index("scenario")
    pick = lambda letter: loss[loss.index.str.startswith(letter + ".")].iloc[0]
    a, b, c, f = pick("A"), pick("B"), pick("C"), pick("F")
    value = o.tables["powertrain/value_retention_by_fuel"].dropna(subset=["retention"]).set_index("fuel_type")
    watch = o.tables["service_risk/watch_list"]
    on = watch[watch["watch"]]
    names = [n.title().replace("Bmw", "BMW") for n in on["model_key"]]
    ev, petrol = value.loc["electric", "retention"] * 100, value.loc["petrol", "retention"] * 100
    millions = lambda x: round(x / 1e6, 2)

    s = _slide(prs, "FleetRisk Lab", "Portfolio project on public data only. Say this before any number.", dark=True)
    _text(s, 0.6, 2.4, 11, 2.2, ["Risk analytics for a used-car and fleet portfolio",
                                 f"{cfg.market_name} market case, amounts in {cur}"], size=28, color=WHITE)
    _text(s, 0.6, 5.9, 11.5, 0.8, "Personal portfolio project built on public data. No BMW or Alphabet data.", size=15, color=PALE)

    s = _slide(prs, "Four risk questions, answered on public data", "These four numbers are the story. Each comes with a limit on its own slide.")
    cards = [(f"{rv['random']['boosting']['median_ape'] * 100:.1f}%", "Median price error on unseen used-car listings"),
             (f"{len(on)} models", "On both the service-defect and value-loss watch list"),
             (f"{cur} {f.p99 / 1e6:.1f}–{a.p99 / 1e6:.1f}m", f"1-in-100 year claims for {cfg.modules['insurance']['simulation']['n_vehicles']:,} self-funded vehicles"),
             (f"{petrol - ev:.0f} points", "Less value kept by electric than petrol cars")]
    for i, (big, label) in enumerate(cards):
        _card(s, 0.6 + (i % 2) * 6.2, 1.75 + (i // 2) * 2.45, 5.9, 2.15, big, label)
    _text(s, 0.6, 6.75, 12, 0.5, "Three separate datasets from different markets. The results cannot be added into one portfolio loss.", size=13, color=GREY)

    s = _slide(prs, "One checked pipeline feeds every model", "Emphasise: no model runs if a data check fails.")
    steps = [("Raw files", "Never edited"), ("Country config", "Columns, rules, limits"), ("Checks and log", "Every removed row counted"),
             ("Four models", "Run only if checks pass"), ("Results", "Finding, number, caveat")]
    for i, (head, body) in enumerate(steps):
        x = 0.6 + i * 2.48
        box = s.shapes.add_shape(MSO_SHAPE.CHEVRON if i else MSO_SHAPE.PENTAGON, Inches(x), Inches(1.9), Inches(2.45), Inches(0.9))
        box.fill.solid()
        box.fill.fore_color.rgb = ACCENT
        box.line.fill.background()
        box.shadow.inherit = False
        _text(s, x, 3.0, 2.3, 0.5, head, size=17, bold=True)
        _text(s, x, 3.55, 2.2, 0.9, body, size=14, color=GREY)
    counts = [(f"{rv['n_listings']:,}", "used-car listings"), (f"{o.metrics['service_risk']['complaints']:,}", "US complaints"),
              (f"{ins['policies']:,}", "insurance policies")]
    for i, (big, label) in enumerate(counts):
        _card(s, 0.6 + i * 4.13, 4.85, 3.9, 1.8, big, label)

    bt = rv
    s = _slide(prs, f"Residual value: typical price error is {bt['random']['boosting']['median_ape'] * 100:.0f}%, higher for new models",
               "Asking prices, not sale prices. No time-based test because listings have no date.")
    _bars(s, 0.6, 1.7, 7.2, 4.6, ["Listings like those seen", "Models never seen"],
          [("Gradient boosting", [bt["random"]["boosting"]["median_ape"] * 100, bt["unseen_model"]["boosting"]["median_ape"] * 100]),
           ("Regression", [bt["random"]["regression"]["median_ape"] * 100, bt["unseen_model"]["regression"]["median_ape"] * 100])],
          "Median price error (%)", "0.0")
    _card(s, 8.3, 1.8, 4.4, 2.05, f"{sim['expected_loss_pct_rv'] * 100:.1f}%", "Expected shortfall against contract value")
    _card(s, 8.3, 4.1, 4.4, 2.05, f"{sim['expected_shortfall_95_pct_rv'] * 100:.1f}%", "Average loss in the worst 5% of outcomes", ALERT)
    _text(s, 0.6, 6.6, 12.1, 0.6, "Limit: asking prices from one snapshot. The tail rests on two assumed market shocks.", size=14, color=GREY)

    s = _slide(prs, f"Service risk: {len(on)} models score high on both defects and value loss",
               "A rank between models, not a failure rate. Complaint counts follow US sales volume.")
    top = watch.dropna(subset=["defect_score"]).sort_values("defect_score", ascending=False).head(8)
    _bars(s, 0.6, 1.7, 6.8, 4.7, [n.title().replace("Bmw", "BMW") for n in top.model_key], [("Defect score", list(top.defect_score.round(2)))],
          "Defect score, highest eight (0 to 1)", "0.00", horizontal=True)
    _text(s, 8.0, 1.85, 4.7, 0.5, "Watch list", size=20, bold=True)
    _text(s, 8.0, 2.45, 4.7, 3.6, [f"{n}: keeps {r * 100:.0f}% of value at 36 months" for n, r in zip(names, on.retention_36m)], size=15)
    _text(s, 0.6, 6.6, 12.1, 0.6, "Limit: US self-reported complaints, matched to listings by model name. No repair costs.", size=14, color=GREY)

    s = _slide(prs, "Self-funding: a few very large claims drive the bad year",
               cfg.modules["insurance"]["data_short"] + " data. Shows method, not fleet damage cost.")
    _bars(s, 0.6, 1.7, 8.0, 4.7, ["All claims", "Without the largest claim", "Claims capped"],
          [("Expected loss", [millions(x.expected_loss) for x in (a, c, b)]), ("99th percentile", [millions(x.p99) for x in (a, c, b)])],
          f"Annual loss, {cur} million, {cfg.modules['insurance']['simulation']['n_vehicles']:,} vehicles", "0.00")
    _card(s, 9.0, 1.8, 3.7, 2.05, f"{ins['cost_share_above_cap'] * 100:.0f}%", f"of claim cost comes from {ins['claims_above_cap']} claims", ALERT)
    _text(s, 9.0, 4.2, 3.7, 2.1, ["Cap or insure large single claims before setting the reserve.",
                                  "The price of that cover is not in the data."], size=15)
    _text(s, 0.6, 6.6, 12.1, 0.6, f"Limit: {cfg.modules['insurance']['data_short']} data. {(1 - ins['share_of_reported_claims_with_amount']) * 100:.0f}% of reported claims have no amount.", size=14, color=GREY)

    s = _slide(prs, f"Electric cars kept {abs(petrol - ev):.0f} points {'less' if ev < petrol else 'more'} value than petrol cars",
               "Same model and power, fitted per fuel type. One snapshot; subsidies and new-price premiums are not separated.")
    pp = cfg.modules["powertrain"]
    _bars(s, 0.6, 1.7, 8.0, 4.7, [i.title() for i in value.index], [("Value kept", list((value.retention * 100).round(1)))],
          f"Value kept from {pp['start']['age_years']} to {pp['end']['age_years']} years (%)", "0")
    _text(s, 9.0, 1.9, 3.7, 0.5, "What to do", size=20, bold=True)
    _text(s, 9.0, 2.5, 3.7, 3.6, ["Give electric cars their own residual value assumption.",
                                  f"95% interval for electric: {value.loc['electric', 'low'] * 100:.0f}% to {value.loc['electric', 'high'] * 100:.0f}%.",
                                  "Complaint data is too thin to compare reliability."], size=15)
    _text(s, 0.6, 6.6, 12.1, 0.6, "Limit: asking prices. Running cost and market share are not yet included.", size=14, color=GREY)

    s = _slide(prs, "A new market needs a config file, not new code", "Be clear: tested with invented data only.")
    for i, (head, body) in enumerate([("Configure", "Columns, fuel labels, cleaning rules, limits and module settings in one file"),
                                      ("Check", "Missing values, ranges, dates, duplicates, row counts and distribution shifts"),
                                      ("Run", "One command runs the configured modules and writes a summary"),
                                      ("Sign off", "Data owner, model owner and a separate risk reviewer")]):
        y = 1.75 + i * 1.15
        dot = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.6), Inches(y), Inches(0.75), Inches(0.75))
        dot.fill.solid()
        dot.fill.fore_color.rgb = ACCENT
        dot.line.fill.background()
        dot.shadow.inherit = False
        tf = dot.text_frame
        tf.text = str(i + 1)
        tf.paragraphs[0].alignment = 2
        tf.paragraphs[0].runs[0].font.color.rgb = WHITE
        _text(s, 1.6, y + 0.14, 2.2, 0.5, head, size=20, bold=True)
        _text(s, 3.9, y + 0.17, 8.7, 0.8, body, size=16)
    _text(s, 0.6, 6.6, 12.1, 0.6, "Limit: the second market is synthetic. No real cross-country comparison yet.", size=14, color=GREY)

    s = _slide(prs, "What these results cannot tell you", "Volunteer these before being asked.")
    limits = [("Sale prices", "Listings show asking prices and have no date or new-car list price."),
              ("Repair costs", "Complaints show where problems cluster, not what they cost."),
              ("Fleet claims", "Claims data is private motor liability from another country."),
              ("Lessor outcomes", "No contract data, no real residual value results, no SAS."),
              ("One portfolio", "Three datasets from different markets cannot be combined."),
              ("Licences", "Source terms are not confirmed. Check before publishing.")]
    for i, (head, body) in enumerate(limits):
        x, y = 0.6 + (i % 3) * 4.13, 1.8 + (i // 3) * 2.45
        box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(3.9), Inches(2.15))
        box.fill.solid()
        box.fill.fore_color.rgb = PALE
        box.line.fill.background()
        box.shadow.inherit = False
        _text(s, x + 0.2, y + 0.2, 3.5, 0.5, head, size=20, bold=True, color=ACCENT)
        _text(s, x + 0.2, y + 0.85, 3.5, 1.2, body, size=15)

    s = _slide(prs, "Next steps: better data before better models", "Close by asking which data the team could share.", dark=True)
    _text(s, 0.6, 1.9, 11.8, 4.5, ["1.  Collect dated listings over several months and test forecasts on later months",
                                   "2.  Add running cost, CO2 and registration shares to the electric comparison",
                                   "3.  Run a real second market and compare errors by segment",
                                   "4.  Replace proxies with repair costs and contract outcomes where access is permitted"],
          size=20, color=WHITE)

    path = o.out / f"fleetrisk_management_summary_{cfg.country}.pptx"
    prs.save(path)
    return path
