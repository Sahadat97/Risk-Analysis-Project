"""Excel summary workbook. Derived figures are formulas; simulation and model outputs are pasted values."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .data import Outputs

FONT = "Arial"
BLUE, GREEN = "0000FF", "008000"
YELLOW = PatternFill("solid", fgColor="FFFF00")
HEAD = PatternFill("solid", fgColor="1F3A4D")
PCT, NUM, MONEY, DEC = "0.0%", "#,##0", "#,##0;(#,##0);-", "0.00"


def _cell(ws, ref, value, fmt=None, color=None, bold=False, fill=None):
    c = ws[ref]
    c.value = value
    c.font = Font(name=FONT, size=10, bold=bold, color=color or "000000")
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    return c


def _header(ws, row, names):
    for i, name in enumerate(names, 1):
        c = _cell(ws, f"{get_column_letter(i)}{row}", name, bold=True, color="FFFFFF", fill=HEAD)
        c.alignment = Alignment(wrap_text=True, vertical="center")


def _title(ws, title, note, widths):
    _cell(ws, "A1", title, bold=True).font = Font(name=FONT, size=14, bold=True)
    _cell(ws, "A2", note).font = Font(name=FONT, size=9, italic=True)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def build(o: Outputs) -> Path:
    cur = o.cfg.currency
    wb = Workbook()

    # ---- Assumptions: every editable input lives here ----
    a = wb.active
    a.title = "Assumptions"
    _title(a, "Assumptions and inputs", "Yellow cells with blue text can be edited. Formulas on other sheets use them.", [46, 16, 90])
    ins = o.cfg.modules["insurance"]
    rv = o.cfg.modules["residual_value"]
    sim = o.tables["insurance/simulation_summary"].set_index("scenario")
    scen = lambda letter: sim[sim.index.str.startswith(letter + ".")].iloc[0]
    base_a, base_f = scen("A"), scen("F")
    n_fleet = ins["simulation"]["n_vehicles"]
    inputs = [
        ("fleet", "Fleet size (vehicles)", n_fleet, NUM, "Spec: self-funded fleet size"),
        ("freq_all", "Claims per vehicle-year, all-policy model rate", base_a.expected_claims / n_fleet, "0.000", "Module 3, scenario A"),
        ("freq_full", "Claims per vehicle-year, full-year policies", base_f.expected_claims / n_fleet, "0.000", "Module 3, scenario F"),
        ("sev", f"Average cost per claim ({cur})", base_a.expected_loss / base_a.expected_claims, MONEY, "Module 3, scenario A expected loss / expected claims"),
        ("contracts", "Lease contracts in the residual value example", 100, NUM, "Illustrative, change freely"),
        ("buffer", "Buffer below median when setting residual value", 0.0, PCT, "0% = contract value is the median forecast"),
    ]
    refs = {}
    _header(a, 4, ["Input", "Value", "Where it comes from"])
    for r, (key, label, value, fmt, source) in enumerate(inputs, 5):
        _cell(a, f"A{r}", label)
        _cell(a, f"B{r}", float(value), fmt, color=BLUE, fill=YELLOW)
        _cell(a, f"C{r}", source)
        refs[key] = f"Assumptions!$B${r}"
    r = 5 + len(inputs) + 1
    _cell(a, f"A{r}", "Fixed model assumptions (changing them here does not rerun the models)", bold=True)
    fixed = [
        ("Snapshot date of the listings", rv["snapshot_date"], "The file has no listing date"),
        ("Residual value horizon (months)", rv["horizon_months"], "config"),
        ("Assumed market price shock (log-price sd)", rv["simulation"]["sigma_market"], "Cannot be measured from one snapshot"),
        ("Assumed fuel-type shock (log-price sd)", rv["simulation"]["sigma_fuel"], "Cannot be measured from one snapshot"),
        ("Claim cap", ins["severity_cap"], f"{cur}; stands for excess cover, whose price is unknown"),
        ("Assumed year-to-year claim swing", ins["simulation"]["sigma_year"], "Judgement"),
    ]
    for r2, (label, value, source) in enumerate(fixed, r + 1):
        _cell(a, f"A{r2}", label)
        _cell(a, f"B{r2}", value, NUM if label.startswith(("Claim cap", "Residual")) else None, color=BLUE)
        _cell(a, f"C{r2}", source)

    # ---- Residual value ranges ----
    ranges = o.tables["residual_value/value_range_36m"].sort_values("model_group").reset_index(drop=True)
    ws = wb.create_sheet("RV ranges")
    _title(ws, f"Value range at {rv['horizon_months']} months ({cur}, asking prices)",
           "10th, 50th and 90th percentile are model outputs (values). The last three columns are formulas. Pooled rows are indicative only.",
           [34, 16, 10, 11, 13, 13, 13, 9, 13, 15, 15])
    _header(ws, 4, ["Vehicle model", "Make", "Fuel", "Power kW", "Low (p10)", "Median (p50)", "High (p90)", "Pooled",
                    "Range width / median", "Contract value after buffer", "Shortfall if value ends at p10"])
    for r, row in enumerate(ranges.itertuples(), 5):
        for col, value, fmt in zip("ABCDEFG", (row.model_group, row.make, row.fuel_type, row.power_kw, row.p10, row.p50, row.p90),
                                   (None, None, None, NUM, MONEY, MONEY, MONEY)):
            _cell(ws, f"{col}{r}", value, fmt)
        _cell(ws, f"H{r}", "yes" if row.pooled else "no")
        _cell(ws, f"I{r}", f"=IF(F{r}>0,(G{r}-E{r})/F{r},0)", PCT)
        _cell(ws, f"J{r}", f"=F{r}*(1-{refs['buffer']})", MONEY, color=GREEN)
        _cell(ws, f"K{r}", f"=MAX(J{r}-E{r},0)", MONEY)
    last = 4 + len(ranges)
    ws.freeze_panes = "B5"
    ws.auto_filter.ref = f"A4:K{last}"

    # ---- Look up one model ----
    c = wb.create_sheet("RV calculator", 1)
    _title(c, "Residual value check for one model", "Type a model name exactly as in the RV ranges sheet into the yellow cell.", [44, 20])
    default = o.tables["residual_value/value_range_36m"].query("pooled == False").sort_values("n_listings_near_horizon", ascending=False).iloc[0].model_group
    _cell(c, "A4", "Vehicle model", bold=True)
    _cell(c, "B4", default, color=BLUE, fill=YELLOW)
    rng = lambda col: f"'RV ranges'!${col}$5:${col}${last}"
    look = lambda col: f'=IFERROR(INDEX({rng(col)},MATCH($B$4,{rng("A")},0)),"model not found")'
    for r, (label, col) in enumerate([("Low value (p10)", "E"), ("Median value (p50)", "F"), ("High value (p90)", "G"),
                                      ("Contract value after buffer", "J"), ("Shortfall per contract at p10", "K")], 5):
        _cell(c, f"A{r}", label)
        _cell(c, f"B{r}", look(col), MONEY, color=GREEN)
    _cell(c, "A10", "Contracts")
    _cell(c, "B10", f"={refs['contracts']}", NUM, color=GREEN)
    _cell(c, "A11", "Total contract value")
    _cell(c, "B11", '=IFERROR(B8*B10,0)', MONEY)
    _cell(c, "A12", "Total shortfall if every car ends at p10")
    _cell(c, "B12", '=IFERROR(B9*B10,0)', MONEY)
    _cell(c, "A13", "Stress case, not a probability: all cars rarely end at p10 together.").font = Font(name=FONT, size=9, italic=True)

    # ---- Defect rates: score rebuilt with formulas ----
    w = o.tables["service_risk/watch_list"].dropna(subset=["defect_score"]).reset_index(drop=True)
    d = wb.create_sheet("Defect rates")
    _title(d, "Defect score and watch list (US complaints and recalls)",
           "Score = average percentile rank of the three measures. A rank between models, not a failure rate.",
           [28, 13, 16, 16, 18, 13, 16, 14, 14])
    _header(d, 4, ["Model", "Recall campaigns per model year", "Share of complaints on costly components",
                   "Share filed within 2 years", "Complaints per model year (not scored)", "Defect score",
                   "Value kept at 36 months (listings)", "Watch list", "Score if value data exists"])
    n = len(w)
    for r, row in enumerate(w.itertuples(), 5):
        _cell(d, f"A{r}", row.model_key)
        _cell(d, f"B{r}", row.recall_campaigns_per_model_year, DEC)
        _cell(d, f"C{r}", row.costly_component_share, PCT)
        _cell(d, f"D{r}", row.early_share_under_2y, PCT)
        _cell(d, f"E{r}", row.complaints_per_model_year, "0.0")
        rank = lambda col: f"(RANK({col}{r},${col}$5:${col}${4 + n},1)+(COUNTIF(${col}$5:${col}${4 + n},{col}{r})-1)/2)/{n}"
        _cell(d, f"F{r}", f"=({rank('B')}+{rank('C')}+{rank('D')})/3", DEC)
        _cell(d, f"G{r}", None if pd.isna(row.retention_36m) else row.retention_36m, PCT)
        end = 4 + n
        _cell(d, f"H{r}", f'=IF(G{r}="","no value data",IF(AND(F{r}>=MEDIAN($I$5:$I${end}),G{r}<=MEDIAN($G$5:$G${end})),"YES","no"))')
        _cell(d, f"I{r}", f'=IF(G{r}="","",F{r})', DEC)

    # ---- Insurance ----
    s = wb.create_sheet("Insurance loss")
    _title(s, f"Self-funded fleet: annual loss ({cur})", "Top block recalculates from the inputs. The simulation table is pasted from Python.",
           [66, 18, 18, 18, 18, 22])
    _header(s, 4, ["Expected loss from the inputs", "All-policy rate", "Full-year rate"])
    for r, label in enumerate(["Expected claims per year", "Expected annual loss", "Expected loss per vehicle"], 5):
        _cell(s, f"A{r}", label)
    for col, freq in (("B", "freq_all"), ("C", "freq_full")):
        _cell(s, f"{col}5", f"={refs['fleet']}*{refs[freq]}", NUM, color=GREEN)
        _cell(s, f"{col}6", f"={col}5*{refs['sev']}", MONEY, color=GREEN)
        _cell(s, f"{col}7", f"=IF({refs['fleet']}>0,{col}6/{refs['fleet']},0)", MONEY, color=GREEN)
    _cell(s, "A8", "A bad year does not scale with fleet size in a straight line, so percentiles below are only for the simulated fleet.").font = Font(name=FONT, size=9, italic=True)
    _header(s, 10, [f"Simulation scenario ({n_fleet:,} vehicles)", "Expected loss", "95th percentile", "99th percentile", "Reserve above expected (99th)", "Expected claims"])
    for r, (name, row) in enumerate(sim.iterrows(), 11):
        _cell(s, f"A{r}", name)
        _cell(s, f"B{r}", row.expected_loss, MONEY)
        _cell(s, f"C{r}", row.p95, MONEY)
        _cell(s, f"D{r}", row.p99, MONEY)
        _cell(s, f"E{r}", f"=D{r}-B{r}", MONEY)
        _cell(s, f"F{r}", row.expected_claims, NUM)

    # ---- Portfolio residual value risk ----
    q = wb.create_sheet("RV portfolio risk")
    _title(q, f"Residual value risk of a simulated portfolio ({cur})", "Pasted from Python. Loss shares are formulas. Depends on the assumed shocks.",
           [22, 20, 18, 18, 22, 18, 18])
    sens = o.tables["residual_value/simulation_sensitivity"]
    _header(q, 4, ["Market shock (sd)", "Fuel-type shock (sd)", "Uplift on contract value", "Contract value", "Expected loss", "Expected loss share", "95% expected shortfall share"])
    for r, row in enumerate(sens.itertuples(), 5):
        _cell(q, f"A{r}", row.sigma_market, DEC)
        _cell(q, f"B{r}", row.sigma_fuel, DEC)
        _cell(q, f"C{r}", row.rv_uplift, PCT)
        _cell(q, f"D{r}", row.rv_total, MONEY)
        _cell(q, f"E{r}", row.expected_loss, MONEY)
        _cell(q, f"F{r}", f"=IF(D{r}>0,E{r}/D{r},0)", PCT)
        _cell(q, f"G{r}", row.expected_shortfall_95_pct_rv, PCT)

    # ---- Powertrain ----
    v = o.tables["powertrain/value_retention_by_fuel"].dropna(subset=["retention"]).reset_index(drop=True)
    p = wb.create_sheet("Powertrain")
    pp = o.cfg.modules["powertrain"]
    _title(p, f"Value kept from {pp['start']['age_years']} to {pp['end']['age_years']} years, same model and power",
           "Running cost, CO2, range and charge time are not included: the source file could not be downloaded.",
           [14, 12, 18, 16, 14, 14, 14, 20])
    _header(p, 4, ["Fuel type", "Listings", "Log value ratio (model)", "Standard error", "Value kept", "95% low", "95% high", f"Points vs {pp['baseline_fuel']}"])
    base_row = 5 + list(v["fuel_type"]).index(pp["baseline_fuel"])
    for r, row in enumerate(v.itertuples(), 5):
        _cell(p, f"A{r}", row.fuel_type)
        _cell(p, f"B{r}", row.n, NUM)
        _cell(p, f"C{r}", row.log_retention, "0.0000")
        _cell(p, f"D{r}", row.se, "0.0000")
        _cell(p, f"E{r}", f"=EXP(C{r})", PCT)
        _cell(p, f"F{r}", f"=EXP(C{r}-1.96*D{r})", PCT)
        _cell(p, f"G{r}", f"=EXP(C{r}+1.96*D{r})", PCT)
        _cell(p, f"H{r}", f"=(E{r}-$E${base_row})*100", "0.0;-0.0;-")

    for ws_ in wb.worksheets:
        ws_.sheet_view.showGridLines = False
        ws_.page_setup.orientation = "landscape"
        ws_.page_setup.fitToWidth = 1
        ws_.page_setup.fitToHeight = 0
        ws_.sheet_properties.pageSetUpPr.fitToPage = True
    path = o.out / f"fleetrisk_summary_{o.cfg.country}.xlsx"
    wb.save(path)
    return path
