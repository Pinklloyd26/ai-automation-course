"""Build an HTML dashboard of the sales figures and the data quality checks.

Run it from the course folder:  python 01-sales-data\\scripts\\build_dashboard.py
Then open output\\dashboard.html in a browser (double-click it).

The page is a single self-contained file: the charts are drawn as SVG by this script,
so it needs no internet connection and nothing extra installed. Neither CSV is changed.
"""
from datetime import datetime
from html import escape

import pandas as pd

from compare_sales import compare, load_trusted
from sales_common import MESSY_CSV, OUTPUT_DIR, TRUSTED_CSV
from validate_csv import validate

OUTPUT = OUTPUT_DIR / "dashboard.html"

W = 520  # chart width in SVG units; charts scale to fit their card


def money(value, pence=True):
    """Format a number as pounds: £1,234.50, or £1,235 with pence=False."""
    return f"£{value:,.2f}" if pence else f"£{value:,.0f}"


def nice_ticks(top, count=4):
    """Round axis ticks: 0, 200, 400... that cover the top value."""
    raw = top / count
    magnitude = 10 ** (len(str(int(raw))) - 1)
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    ticks = [0]
    while ticks[-1] < top:
        ticks.append(ticks[-1] + step)
    return ticks


def bar_path(x, y, length, thickness, direction="right"):
    """A bar with a 4px rounded data-end and a square end at the baseline."""
    r = min(4, abs(length), thickness / 2)
    if direction == "right":
        end = x + length
        return (f"M{x},{y} H{end - r} Q{end},{y} {end},{y + r} V{y + thickness - r} "
                f"Q{end},{y + thickness} {end - r},{y + thickness} H{x} Z")
    if direction == "left":
        end = x - length
        return (f"M{x},{y} H{end + r} Q{end},{y} {end},{y + r} V{y + thickness - r} "
                f"Q{end},{y + thickness} {end + r},{y + thickness} H{x} Z")
    # "up": x is the left edge, y is the baseline
    top = y - length
    return (f"M{x},{y} V{top + r} Q{x},{top} {x + r},{top} H{x + thickness - r} "
            f"Q{x + thickness},{top} {x + thickness},{top + r} V{y} Z")


def hbar_chart(labels, values, value_text, tips):
    """Horizontal bars, one series, value at each bar's tip."""
    value_w, row, bar_h = 78, 34, 18
    label_w = max(118, 7.5 * max(len(str(label)) for label in labels) + 16)  # room for the longest label
    plot_w = W - label_w - value_w
    top = max(values)
    height = row * len(values) + 8
    parts = [f'<svg viewBox="0 0 {W} {height}" role="img" class="chart">']
    for i, (label, value, text, tip) in enumerate(zip(labels, values, value_text, tips)):
        y = 4 + i * row + (row - bar_h) / 2
        length = plot_w * value / top if top else 0
        parts.append(
            f'<g class="mark" tabindex="0" data-tip="{escape(tip)}">'
            f'<rect class="hit" x="0" y="{4 + i * row}" width="{W}" height="{row}"/>'
            f'<text class="label" x="{label_w - 10}" y="{y + bar_h / 2}" text-anchor="end">{escape(label)}</text>'
            f'<path class="s1" d="{bar_path(label_w, y, length, bar_h)}"/>'
            f'<text class="value" x="{label_w + length + 6}" y="{y + bar_h / 2}">{escape(text)}</text></g>')
    parts.append(f'<line class="axis" x1="{label_w}" x2="{label_w}" y1="0" y2="{height}"/></svg>')
    return "".join(parts)


def column_chart(labels, values, tips):
    """Vertical columns with a y-axis; only the highest column is labelled."""
    left, bottom, top_pad, height = 52, 26, 22, 230
    plot_w, plot_h = W - left - 8, height - bottom - top_pad
    ticks = nice_ticks(max(values))
    scale = plot_h / ticks[-1]
    base = height - bottom
    band = plot_w / len(values)
    col_w = min(24, band * 0.6)
    best = values.index(max(values))
    parts = [f'<svg viewBox="0 0 {W} {height}" role="img" class="chart">']
    for t in ticks:
        y = base - t * scale
        parts.append(f'<line class="{"axis" if t == 0 else "gridline"}" x1="{left}" x2="{W - 8}" y1="{y}" y2="{y}"/>'
                     f'<text class="tick" x="{left - 8}" y="{y}" text-anchor="end">{money(t, False)}</text>')
    for i, (label, value, tip) in enumerate(zip(labels, values, tips)):
        x = left + i * band + (band - col_w) / 2
        h = value * scale
        cap = (f'<text class="value" x="{x + col_w / 2}" y="{base - h - 8}" text-anchor="middle">'
               f'{money(value)}</text>') if i == best else ""
        parts.append(
            f'<g class="mark" tabindex="0" data-tip="{escape(tip)}">'
            f'<rect class="hit" x="{left + i * band}" y="{top_pad}" width="{band}" height="{plot_h}"/>'
            f'<path class="s1" d="{bar_path(x, base, h, col_w, "up")}"/>{cap}'
            f'<text class="tick" x="{x + col_w / 2}" y="{base + 16}" text-anchor="middle">{escape(label)}</text></g>')
    parts.append("</svg>")
    return "".join(parts)


def diverging_chart(labels, values, tips):
    """Bars either side of zero: blue = we're higher than trusted, red = lower."""
    label_w, pad, row, bar_h = 118, 74, 34, 18
    zero = label_w + pad + (W - label_w - 2 * pad) / 2
    half = (W - label_w - 2 * pad) / 2
    biggest = max(abs(v) for v in values) or 1
    height = row * len(values) + 8
    parts = [f'<svg viewBox="0 0 {W} {height}" role="img" class="chart">']
    for i, (label, value, tip) in enumerate(zip(labels, values, tips)):
        y = 4 + i * row + (row - bar_h) / 2
        length = half * abs(value) / biggest
        text = "No difference" if value == 0 else f"{'+' if value > 0 else '-'}{money(abs(value))}"
        if value > 0:
            bar = f'<path class="s1" d="{bar_path(zero, y, length, bar_h, "right")}"/>'
            tx, anchor = zero + length + 6, "start"
        elif value < 0:
            bar = f'<path class="neg" d="{bar_path(zero, y, length, bar_h, "left")}"/>'
            tx, anchor = zero - length - 6, "end"
        else:
            bar, tx, anchor = "", zero + 6, "start"
        parts.append(
            f'<g class="mark" tabindex="0" data-tip="{escape(tip)}">'
            f'<rect class="hit" x="0" y="{4 + i * row}" width="{W}" height="{row}"/>'
            f'<text class="label" x="{label_w - 10}" y="{y + bar_h / 2}" text-anchor="end">{escape(label)}</text>'
            f'{bar}<text class="value" x="{tx}" y="{y + bar_h / 2}" text-anchor="{anchor}">{text}</text></g>')
    parts.append(f'<line class="axis" x1="{zero}" x2="{zero}" y1="0" y2="{height}"/></svg>')
    return "".join(parts)


def table(df, money_columns=()):
    """Turn a table into HTML, showing the given columns as money."""
    df = df.copy()
    for col in money_columns:
        df[col] = pd.to_numeric(df[col], errors="coerce").map(lambda v: "" if pd.isna(v) else money(v))
    return df.to_html(index=False, na_rep="", border=0, classes="data")


def card(title, subtitle, body, wide=False):
    """A dashboard panel with a title, a subtitle and any content (a chart or table)."""
    return (f'<section class="card{" wide" if wide else ""}"><h3>{escape(title)}</h3>'
            f'<p class="sub">{escape(subtitle)}</p>{body}</section>')


def tile(label, value, note="", hero=False):
    """A headline-number box; hero=True makes it double size."""
    return (f'<div class="tile{" hero" if hero else ""}"><div class="tile-label">{escape(label)}</div>'
            f'<div class="tile-value">{escape(value)}</div>'
            f'{f"<div class=tile-note>{note}</div>" if note else ""}</div>')


def main():
    """Gather the figures, draw the charts and write the dashboard HTML file."""
    trusted = load_trusted()
    checks = compare()
    raw = validate(MESSY_CSV, TRUSTED_CSV, "Order_ID")

    # --- Sales figures (from the trusted data) ---------------------------------------
    revenue = trusted["Revenue"].sum()
    orders = len(trusted)
    units = int(trusted["Quantity"].sum())
    first, last = trusted["Date"].min(), trusted["Date"].max()
    period = f"{first.day}–{last.day} {last:%B %Y}"  # e.g. 1–10 September 2026

    def grouped(column):
        """Revenue, orders and units for each value in a column, highest revenue first."""
        g = trusted.groupby(column).agg(Revenue=("Revenue", "sum"), Orders=("Order_ID", "count"),
                                        Units=("Quantity", "sum"))
        return g.sort_values("Revenue", ascending=False)

    def sales_bars(column):
        """A revenue bar chart for one column, e.g. Region."""
        g = grouped(column)
        return hbar_chart(list(g.index), list(g["Revenue"]), [money(v) for v in g["Revenue"]],
                          [f"{k}: {money(r['Revenue'])} from {r['Orders']} orders, {r['Units']} units"
                           for k, r in g.iterrows()])

    daily = trusted.groupby("Date").agg(Revenue=("Revenue", "sum"), Orders=("Order_ID", "count"))
    daily_chart = column_chart(
        [f"{d.day} Sep" if d.month == 9 else f"{d:%d %b}" for d in daily.index],
        list(daily["Revenue"]),
        [f"{d:%a %d %b}: {money(r['Revenue'])} from {r['Orders']} orders" for d, r in daily.iterrows()])

    # --- Data quality ----------------------------------------------------------------
    score = dict(zip(checks["scorecard"]["Measure"], checks["scorecard"]["Result"]))
    raw_score = dict(zip(raw["summary"]["Check"], raw["summary"]["Result"]))
    silent = int(score["Wrong cells NOT flagged (silent errors)"])

    by_type = raw["by_type"]
    type_chart = hbar_chart(list(by_type["Difference"]), list(by_type["Cells"]),
                            [str(n) for n in by_type["Cells"]],
                            [f"{d}: {n} cell(s) in the raw file" for d, n in
                             zip(by_type["Difference"], by_type["Cells"])])

    region = checks["region"][checks["region"]["Region"] != "Total"].sort_values("Region")
    gap_chart = diverging_chart(
        list(region["Region"]), list(region["Difference"]),
        [f"{r['Region']}: cleaned {money(r['Our revenue'])}, trusted {money(r['Trusted revenue'])}"
         for _, r in region.iterrows()])

    attention = checks["orders"][checks["orders"]["Status"] != "Matched - all correct"]
    silent_note = ('<span class="ok">✓ Every wrong cell was flagged for review</span>' if silent == 0
                   else f'<span class="warn">⚠ {silent} wrong cell(s) were not flagged</span>')

    data_table = trusted.assign(Date=trusted["Date"].dt.strftime("%Y-%m-%d"))

    html = f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sales dashboard</title>
<style>
  :root {{
    color-scheme: light;
    --page: #f9f9f9; --surface: #ffffff; --ink: #191919; --ink-2: #666666;
    --grid: #e7e7e7; --axis: #c2c2c2; --border: rgba(11,11,11,0.10);
    --s1: #257de0; --neg: #ec4647; --good: #006c10; --warn: #b26b00; --hover: rgba(11,11,11,0.04);
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      color-scheme: dark;
      --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink-2: #9c9c9c;
      --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
      --s1: #338ced; --neg: #eb6263; --good: #53c556; --warn: #fbb315; --hover: rgba(255,255,255,0.05);
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--page); color: var(--ink);
         font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 1180px; margin: 0 auto; padding: 32px 24px 64px; }}
  header h1 {{ font-size: 26px; margin: 0 0 4px; font-weight: 600; }}
  header p {{ margin: 0; color: var(--ink-2); }}
  h2 {{ font-size: 18px; font-weight: 600; margin: 40px 0 4px; }}
  h2 + p {{ margin: 0 0 16px; color: var(--ink-2); }}
  .tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-top: 24px; }}
  .tile, .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; }}
  .tile {{ padding: 16px 18px; }}
  .tile-label {{ color: var(--ink-2); font-size: 13px; }}
  .tile-value {{ font-size: 26px; font-weight: 600; margin-top: 4px; }}
  .tile.hero .tile-value {{ font-size: 48px; line-height: 1.1; }}
  .tile.hero {{ grid-column: span 2; }}
  .tile-note {{ color: var(--ink-2); font-size: 13px; margin-top: 4px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(440px, 1fr)); gap: 16px; }}
  .card {{ padding: 18px 20px; }}
  .card.wide {{ grid-column: 1 / -1; }}
  .card h3 {{ margin: 0; font-size: 15px; font-weight: 600; }}
  .sub {{ margin: 2px 0 12px; color: var(--ink-2); font-size: 13px; }}
  svg.chart {{ width: 100%; height: auto; display: block; overflow: visible; }}
  svg text {{ font: 13px system-ui, -apple-system, "Segoe UI", sans-serif; dominant-baseline: central; }}
  .label {{ fill: var(--ink); }}
  .value {{ fill: var(--ink); font-weight: 600; }}
  .tick {{ fill: var(--ink-2); font-size: 12px; font-variant-numeric: tabular-nums; }}
  .gridline {{ stroke: var(--grid); stroke-width: 1; }}
  .axis {{ stroke: var(--axis); stroke-width: 1; }}
  .s1 {{ fill: var(--s1); }}
  .neg {{ fill: var(--neg); }}
  .hit {{ fill: transparent; }}
  .mark {{ outline: none; cursor: default; }}
  .mark:hover .hit, .mark:focus-visible .hit {{ fill: var(--hover); }}
  .key {{ display: flex; gap: 16px; color: var(--ink-2); font-size: 13px; margin: -4px 0 10px; }}
  .key span::before {{ content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 2px;
                      margin-right: 6px; vertical-align: -1px; background: var(--c); }}
  .ok {{ color: var(--good); font-weight: 600; }}
  .warn {{ color: var(--warn); font-weight: 600; }}
  table.data {{ width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }}
  table.data th {{ text-align: left; color: var(--ink-2); font-weight: 600; border-bottom: 1px solid var(--axis);
                   padding: 6px 8px; }}
  table.data td {{ border-bottom: 1px solid var(--grid); padding: 6px 8px; }}
  details {{ margin-top: 16px; }}
  summary {{ cursor: pointer; font-weight: 600; }}
  #tip {{ position: fixed; pointer-events: none; background: var(--ink); color: var(--surface);
          padding: 6px 10px; border-radius: 6px; font-size: 13px; max-width: 320px; z-index: 10; }}
  footer {{ margin-top: 40px; color: var(--ink-2); font-size: 12px; }}
</style>
</head>
<body>
<main>
<header>
  <h1>Sales dashboard</h1>
  <p>{period} · {orders} orders across {trusted["Region"].nunique()} regions · source: trusted data (sales.csv)</p>
</header>

<div class="tiles">
  {tile("Revenue", money(revenue), hero=True)}
  {tile("Orders", f"{orders}")}
  {tile("Units sold", f"{units}")}
  {tile("Average order", money(revenue / orders))}
</div>

<h2>Sales</h2>
<p>All figures from the trusted file. Hover over any bar for detail.</p>
<div class="grid">
  {card("Revenue by region", "Total revenue, highest first", sales_bars("Region"))}
  {card("Revenue by product", "Total revenue, highest first", sales_bars("Product"))}
  {card("Daily revenue", "Revenue per day; the best day is labelled", daily_chart)}
  {card("Revenue by salesperson", "Total revenue, highest first", sales_bars("Salesperson"))}
</div>

<h2>Data quality</h2>
<p>How the messy file compared with the trusted one, before and after the cleaning script.</p>
<div class="tiles">
  {tile("Raw file: cells matching", raw_score["Cells that match"].split()[1].strip("()"),
        "before cleaning")}
  {tile("After cleaning: cells matching", score["Cells correct"].split()[1].strip("()"),
        "after clean_sales.py")}
  {tile("Automatic fixes correct", score["Automatic fixes verified correct"])}
  {tile("Silent errors", str(silent), silent_note)}
  {tile("Revenue gap", score["Difference"], "cleaned vs trusted")}
</div>
<div class="grid" style="margin-top:16px">
  {card("What was wrong with the raw file", "Cells that differ from the trusted file, by type of problem", type_chart)}
  {card("Revenue gap by region", "Cleaned revenue minus trusted revenue",
        '<div class="key"><span style="--c:var(--s1)">Cleaned is higher</span>'
        '<span style="--c:var(--neg)">Cleaned is lower</span></div>' + gap_chart)}
  {card("Orders that need attention", "Every one of these was flagged by the cleaning script",
        table(attention, ["Our revenue", "Trusted revenue"]), wide=True)}
  {card("Cells still wrong after cleaning", "Values the data alone couldn't tell us",
        table(checks["differences"]), wide=True)}
</div>

<details>
  <summary>Show the trusted data ({orders} rows)</summary>
  {table(data_table, ["Unit_Price", "Revenue"])}
</details>

<footer>Built by build_dashboard.py on {datetime.now():%d %B %Y at %H:%M}.
Raw file: messy_sales.csv · Trusted file: sales.csv</footer>
</main>
<div id="tip" hidden></div>
<script>
  const tip = document.getElementById("tip");
  const show = (el, x, y) => {{
    tip.textContent = el.dataset.tip; tip.hidden = false;
    tip.style.left = Math.min(x + 14, innerWidth - tip.offsetWidth - 8) + "px";
    tip.style.top = (y + 14) + "px";
  }};
  document.querySelectorAll("[data-tip]").forEach(el => {{
    el.addEventListener("mousemove", e => show(el, e.clientX, e.clientY));
    el.addEventListener("mouseleave", () => tip.hidden = true);
    el.addEventListener("focus", () => {{ const r = el.getBoundingClientRect(); show(el, r.left + r.width / 2, r.top); }});
    el.addEventListener("blur", () => tip.hidden = true);
  }});
</script>
</body>
</html>"""

    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"Dashboard saved to {OUTPUT}")
    print("Open it by double-clicking the file, or right-click it in VS Code and choose 'Reveal in File Explorer'.")


if __name__ == "__main__":
    main()
