"""The written risk report. Findings text comes from each module's results.md; method and limits are written here."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .data import Outputs, quality_log

INK = RGBColor(0x1F, 0x3A, 0x4D)


def retention_chart(o: Outputs, path: Path) -> Path:
    v = o.tables["powertrain/value_retention_by_fuel"].dropna(subset=["retention"])
    fig, ax = plt.subplots(figsize=(6.5, 3))
    err = [(v.retention - v.low) * 100, (v.high - v.retention) * 100]
    ax.bar(v.fuel_type, v.retention * 100, yerr=err, capsize=5, color="#2F6F8F")
    ax.set_ylabel("Value kept (%)")
    ax.set_ylim(0, 100)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)
    return path


def _field(paragraph, code: str):
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, code), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.text = text
        run._r.append(el)


def _shade(cell, hex_fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_fill)
    cell._tc.get_or_add_tcPr().append(shd)


def table(doc, header, rows, widths, size=9):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, name in enumerate(header):
        t.rows[0].cells[i].text = str(name)
        _shade(t.rows[0].cells[i], "DCE8EE")
    for row in rows:
        cells = t.add_row().cells
        for i, value in enumerate(row):
            cells[i].text = str(value)
    repeat = OxmlElement("w:tblHeader")
    t.rows[0]._tr.get_or_add_trPr().append(repeat)
    for row in t.rows:
        for i, cell in enumerate(row.cells):
            cell.width = Inches(widths[i])
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(0)
                for run in p.runs:
                    run.font.size = Pt(size)
    for i, col in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
        col.set(qn("w:w"), str(int(widths[i] * 1440)))
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return t


def findings(doc, o: Outputs, module: str):
    intro, items = o.findings[module]
    p = doc.add_paragraph()
    p.add_run(intro).italic = True
    for title, text, caveat in items:
        doc.add_heading(title, 3)
        doc.add_paragraph(text)
        p = doc.add_paragraph()
        p.add_run("Caveat: ").bold = True
        p.add_run(caveat)


def method(doc, lines):
    doc.add_heading("Method", 2)
    for line in lines:
        doc.add_paragraph(line, style="List Bullet")


def figure(doc, path: Path, caption: str):
    if path.exists():
        doc.add_picture(str(path), width=Inches(6.3))
        p = doc.add_paragraph()
        run = p.add_run(caption)
        run.italic, run.font.size = True, Pt(9)


def build(o: Outputs) -> Path:
    cfg, cur = o.cfg, o.cfg.currency
    mods = cfg.modules
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(0.9)
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(11)
    st.paragraph_format.space_after = Pt(6)
    for name, size in (("Title", 24), ("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11)):
        s = doc.styles[name]
        s.font.name, s.font.size, s.font.color.rgb = "Calibri", Pt(size), INK
        fonts = s.element.get_or_add_rPr().get_or_add_rFonts()
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
            fonts.attrib.pop(qn(attr), None)
    footer = sec.footer.paragraphs[0]
    footer.alignment = 1
    _field(footer, "PAGE")

    rvm, ins = o.metrics["residual_value"], o.metrics["insurance"]
    sim = rvm["simulation_main"]
    loss = o.tables["insurance/simulation_summary"].set_index("scenario")
    pick = lambda letter: loss[loss.index.str.startswith(letter + ".")].iloc[0]
    a_, f_ = pick("A"), pick("F")
    value = o.tables["powertrain/value_retention_by_fuel"].set_index("fuel_type")
    watch = o.tables["service_risk/watch_list"]
    watch_names = ", ".join(watch[watch["watch"]]["model_key"].str.title()) or "none"
    money = lambda x: f"{cur} {x / 1e6:.2f}m"

    doc.add_heading("FleetRisk Lab: risk analytics for a used-car and fleet portfolio", 0)
    doc.add_paragraph(f"Market: {cfg.country} ({cfg.market_name}). Currency: {cur}. Prepared {date.today():%d %B %Y}.")
    doc.add_paragraph("A personal portfolio project built only on public data. It contains no BMW or Alphabet data, "
                      "no contract data and no lessor results. It demonstrates method; the figures are not estimates for any real portfolio.")

    doc.add_heading("Summary", 1)
    table(doc, ["Question", "Result", "Main limit"], [
        ["What might a car be worth at 36 months?",
         f"Median price error {rvm['random']['boosting']['median_ape'] * 100:.1f}% on unseen listings; simulated expected shortfall {sim['expected_shortfall_95_pct_rv'] * 100:.1f}% of contract value",
         "Asking prices; market shocks assumed"],
        ["Which models carry service risk?", f"Watch list: {watch_names}", "US complaints; a rank, not a failure rate"],
        ["What does self-funding cost in a bad year?",
         f"Expected {money(f_.expected_loss)} to {money(a_.expected_loss)}, 99th percentile {money(f_.p99)} to {money(a_.p99)}",
         mods["insurance"]["data_short"] + " data"],
        ["Do electric cars lose value faster?",
         f"Value kept: electric {value.loc['electric', 'retention'] * 100:.0f}%, petrol {value.loc['petrol', 'retention'] * 100:.0f}%",
         "Asking prices, one snapshot"],
        ["Can it roll out to another market?", "Yes by configuration in an end-to-end test", "Second market tested on synthetic data only"],
    ], [1.8, 2.9, 1.75])
    doc.add_heading("What a risk team could take from this", 2)
    for line in (
        f"Hold residual value risk per fuel type. In these listings electric cars kept {'less' if value.loc['electric', 'retention'] < value.loc['petrol', 'retention'] else 'more'} value than petrol cars of the same model and power.",
        "Treat the simulated residual value tail as conditional on the assumed market shocks, and test them before relying on it.",
        "Price or cap large single claims before setting a self-funding reserve. A few claims drive the bad year.",
        "Use complaint data to decide where to look first, then confirm with repair cost data.",
    ):
        doc.add_paragraph(line, style="List Bullet")

    doc.add_heading("Data and pipeline", 1)
    doc.add_paragraph("Each dataset has a column mapping, cleaning rules and checks in one country configuration file. Raw files are never "
                      "changed. Every removed row is counted in the data quality log (appendix). No model runs if a check fails.")
    table(doc, ["Used in", "Source", "Access", "Licence status"], [
        ["Modules 1, 4", "Used-car listings (Kaggle, scraped from AutoScout24)", "Manual download", "Not confirmed"],
        ["Modules 2, 4", "NHTSA complaints and recalls, bulk files", "Public download", "US government data; terms not checked"],
        ["Module 3", "freMTPL2 frequency and severity", "Public mirror", "GPL-2.0 per mirror page; not confirmed"],
    ], [1.0, 2.6, 1.2, 1.65])

    doc.add_heading("1. Residual value", 1)
    rv = mods["residual_value"]
    method(doc, [
        f"Listings are read as a snapshot dated {rv['snapshot_date']}. Exact duplicates, implausible prices and extreme outliers are removed and logged.",
        "Two models predict the logarithm of price from age, mileage, power, fuel, make and model: a linear regression and gradient boosting.",
        "Accuracy is tested on a random hold-out and on vehicle models left out of training. A time-based split is not possible.",
        f"10th, 50th and 90th percentile models give a value range at {rv['horizon_months']} months.",
        "A portfolio simulation adds assumed market-wide and fuel-type price shocks to the model's vehicle-level spread.",
    ])
    findings(doc, o, "residual_value")
    figure(doc, o.dir / "residual_value" / "depreciation_curves.png", "Median asking price relative to the youngest listings, by age.")
    bt = o.tables["residual_value/backtest_by_segment"]
    fb = bt[(bt.segment_type == "fuel_type") & (bt.model == "boosting") & (bt.split == "random")]
    doc.add_heading("Error by fuel type (boosting, random hold-out)", 3)
    table(doc, ["Fuel type", "Listings", "Median error", "Bias (log)"],
          [[r.segment, f"{r.n:,}", f"{r.median_ape * 100:.1f}%", f"{r.bias_log:+.3f}"] for r in fb.itertuples()], [1.8, 1.2, 1.2, 1.2])
    sens = o.tables["residual_value/simulation_sensitivity"]
    doc.add_heading("Sensitivity of the portfolio loss", 3)
    table(doc, ["Market shock", "Fuel shock", "Contract value uplift", "Expected loss", "95% expected shortfall"],
          [[f"{r.sigma_market:.2f}", f"{r.sigma_fuel:.2f}", f"{r.rv_uplift * 100:.0f}%", f"{r.expected_loss_pct_rv * 100:.1f}%",
            f"{r.expected_shortfall_95_pct_rv * 100:.1f}%"] for r in sens.itertuples()], [1.1, 1.1, 1.4, 1.2, 1.5])

    doc.add_heading("2. Service and maintenance", 1)
    sr = mods["service_risk"]
    method(doc, [
        f"Complaints and recalls for {len(sr['models'])} models sold in the US and Europe, model years {sr['model_years'][0]} to {sr['model_years'][1]}, first {sr['early_life_years']} years of life.",
        "Components are grouped; records are loaded into a SQLite database.",
        "The defect score averages the percentile rank of recall campaigns per model year, share of complaints on costly components and share filed within two years.",
        "A model is on the watch list when it is at or above the median on both defect score and value loss, among models that have both.",
    ])
    findings(doc, o, "service_risk")
    figure(doc, o.dir / "service_risk" / "component_heatmap.png", "Share of each model's complaints by component group.")
    figure(doc, o.dir / "service_risk" / "timing_curves.png", "Cumulative share of complaints by vehicle age. This is timing, not survival of vehicles.")
    w = watch.dropna(subset=["defect_score"]).sort_values("defect_score", ascending=False)
    table(doc, ["Model", "Defect score", "Recalls per model year", "Costly share", "Value kept", "Watch"],
          [[r.model_key.title(), f"{r.defect_score:.2f}", f"{r.recall_campaigns_per_model_year:.1f}", f"{r.costly_component_share * 100:.0f}%",
            "n/a" if r.retention_36m != r.retention_36m else f"{r.retention_36m * 100:.0f}%", "yes" if r.watch else ""] for r in w.itertuples()],
          [2.3, 0.8, 1.0, 0.8, 0.8, 0.6])

    doc.add_heading("3. Self-funded insurance", 1)
    ip = mods["insurance"]
    method(doc, [
        f"Claim frequency: Poisson regression with exposure as offset, compared with boosting; claim count capped at {ip['claim_count_cap']}.",
        f"Claim severity: Gamma regression, with and without a cap of {cur} {ip['severity_cap']:,} per claim.",
        f"Calibration by risk decile on a {ip['holdout_share'] * 100:.0f}% hold-out.",
        f"Simulation of {ip['simulation']['n_vehicles']:,} vehicles for {ip['simulation']['n_years']:,} years, drawing claim amounts from those observed.",
        "The frequency regression is repeated in R and the coefficients are compared.",
    ])
    findings(doc, o, "insurance")
    figure(doc, o.dir / "insurance" / "calibration.png", "Predicted against actual by risk decile.")
    figure(doc, o.dir / "insurance" / "loss_distribution.png", "Simulated annual fleet loss.")
    table(doc, ["Scenario", "Expected", "95th", "99th"],
          [[name, money(r.expected_loss), money(r.p95), money(r.p99)] for name, r in loss.iterrows()], [3.6, 0.95, 0.95, 0.95])

    doc.add_heading("4. Electric versus combustion vehicles", 1)
    pp = mods["powertrain"]
    method(doc, [
        f"A separate price regression per fuel type, holding model and power fixed, on cars up to {pp['max_age_months']} months old.",
        f"Value kept compares {pp['start']['age_years']} years and {pp['start']['mileage_km']:,} km with {pp['end']['age_years']} years and {pp['end']['mileage_km']:,} km.",
        "Module 2 complaints are split by powertrain and theme.",
    ])
    findings(doc, o, "powertrain")
    figure(doc, retention_chart(o, o.out / "retention_by_fuel.png"), "Value kept by fuel type with 95% intervals.")
    themes = o.tables["powertrain/complaint_themes_by_powertrain"].pivot(index="theme", columns="powertrain", values="share")
    table(doc, ["Theme"] + list(themes.columns), [[i] + [f"{x * 100:.0f}%" for x in row] for i, row in themes.iterrows()],
          [2.4] + [1.1] * len(themes.columns))
    doc.add_heading("Not covered", 3)
    doc.add_paragraph("Energy cost, tailpipe CO2, range and charge time are missing because the FuelEconomy.gov file could not be downloaded "
                      "(site down for maintenance). Registration shares by country are missing because no bulk download was confirmed. "
                      "Battery health and model turnover are plausible drivers of electric value risk, but these data measure neither.")

    doc.add_heading("5. Rollout to other countries", 1)
    method(doc, [
        "One configuration file per country holds file paths, column names, fuel labels, cleaning rules, check limits and module settings.",
        "One command checks the data, runs the configured modules and writes a summary.",
        "Checks cover missing values, ranges, dates, duplicates, unknown labels, row counts and shifts in price, mileage and vehicle age.",
        "A runbook lists what to change, which checks must pass and who signs off.",
    ])
    doc.add_paragraph("An automated test runs an invented second market through the whole chain with a new configuration and no code change. "
                      "It shows the mechanism works. It says nothing about model accuracy in another market. "
                      "No second real dataset was used, and no independent review has taken place.")

    doc.add_heading("Limits and out of scope", 1)
    for line in (
        "Asking prices, not sale prices; no new-car list price and no listing date, so no test over time.",
        "Complaint data is US and self-reported; it has no sales volume, fleet size or repair cost.",
        f"Claims data is {mods['insurance']['data_short']}, not fleet or leasing damage cover, and {(1 - ins['share_of_reported_claims_with_amount']) * 100:.0f}% of reported claims have no amount.",
        "The three datasets describe different markets and cannot be combined into one portfolio loss.",
        "Out of scope: SAS, BMW or Alphabet contract data, real European maintenance costs, real lease residual outcomes.",
        "Data licences are not confirmed. Check them before publishing data or results.",
    ):
        doc.add_paragraph(line, style="List Bullet")
    doc.add_heading("Next steps", 2)
    for line in ("Obtain listings with dates from several months, then test forecasts on later months.",
                 "Add running cost and registration data to the electric comparison.",
                 "Add a real second market and compare errors by segment.",
                 "Replace proxies with repair cost and contract outcome data where access is permitted."):
        doc.add_paragraph(line, style="List Bullet")

    doc.add_page_break()
    doc.add_heading("Appendix A: data quality log", 1)
    log = quality_log(o)
    table(doc, ["Step", "Dataset", "Rule", "Rows before", "Removed", "Note"],
          [[r.step, r.dataset, r.rule, f"{int(r.rows_before):,}", f"{int(r.rows_removed):,}", r.note] for r in log.itertuples()],
          [0.9, 0.95, 1.7, 0.7, 0.65, 1.55], size=8)
    doc.add_heading("Appendix B: data checks", 1)
    rows, dataset = [], ""
    for line in (o.dir / "data_checks.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            dataset = line[3:].split("(")[0].strip()
        elif line.startswith("|") and ("| pass |" in line or "| FAIL |" in line):
            rows.append([dataset] + [c.strip() for c in line.strip("|").split("|")])
    table(doc, ["Dataset", "Check", "Result", "Detail"], rows, [1.1, 1.7, 0.55, 3.1], size=8)

    path = o.out / f"fleetrisk_report_{cfg.country}.docx"
    doc.save(path)
    return path
