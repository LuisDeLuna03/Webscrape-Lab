import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path

DEFAULT_HTML_PATH = "Starlink.html"
DEFAULT_CSV_PATH = "starlink_daily_usage.csv"
DEFAULT_HTML_REPORT_PATH = "starlink_usage_report.html"

PERIOD_ORDER = ["Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct"]
MONTH_NAME_TO_INDEX = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6, "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}

BILLING_PERIOD_STARTS = {
    "Nov-Dec": (2025, 11, 17),
    "Dec-Jan": (2025, 12, 17),
    "Jan-Feb": (2026, 1, 17),
    "Feb-Mar": (2026, 2, 17),
    "Mar-Apr": (2026, 3, 17),
    "Apr-May": (2026, 4, 17),
    "May-Jun": (2026, 5, 17),
}


def format_row_date(period, day):
    start = BILLING_PERIOD_STARTS.get(period)
    if not start or day is None:
        return ""
    try:
        start_date = datetime(start[0], start[1], start[2])
        target_date = start_date + timedelta(days=day - 1)
        return f"{target_date.month}/{target_date.day}/{str(target_date.year)[2:]}"
    except Exception:
        return ""


def read_html(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def parse_axis_labels(html):
    pattern = re.compile(
        r'<g[^>]*transform="translate\(0,\s*([0-9\.]+)\)"[^>]*>\s*<text[^>]*>(.*?)</text>',
        re.IGNORECASE | re.DOTALL,
    )
    labels = []
    for match in pattern.findall(html):
        y_str, text_block = match
        text_block = unescape(text_block)
        tspan_matches = re.findall(r'<tspan[^>]*>(.*?)</tspan>', text_block, re.IGNORECASE | re.DOTALL)
        if tspan_matches:
            text = " ".join(m.strip() for m in tspan_matches if m.strip())
        else:
            text = re.sub(r'<[^>]+>', '', text_block).strip()

        if not text:
            continue
        if not re.search(r'\bGB\b|\bMB\b|\bTB\b', text, re.IGNORECASE):
            continue

        cleaned = re.sub(r"[^0-9.\-]", "", text)
        if cleaned:
            try:
                labels.append((float(cleaned), float(y_str)))
            except ValueError:
                continue
    return labels


def parse_rect_attributes(rect_html):
    def find_attr(name):
        match = re.search(rf'{name}="([^"]*)"', rect_html, re.IGNORECASE)
        return match.group(1) if match else None

    return {
        "class": find_attr("class") or "",
        "fill": (find_attr("fill") or "").strip(),
        "x": float(find_attr("x")) if find_attr("x") and re.match(r"^[0-9\.]+$", find_attr("x")) else None,
        "y": float(find_attr("y")) if find_attr("y") and re.match(r"^[0-9\.]+$", find_attr("y")) else None,
        "height": float(find_attr("height")) if find_attr("height") and re.match(r"^[0-9\.]+$", find_attr("height")) else None,
        "opacity": find_attr("opacity") or "",
    }


def parse_bar_series(html):
    rect_pattern = re.compile(r'<rect\b[^>]*>', re.IGNORECASE)
    bars = []
    for rect_html in rect_pattern.findall(html):
        bar = parse_rect_attributes(rect_html)
        if "MuiBarElement-root" in bar["class"]:
            bars.append(bar)
    return bars


def extract_total_usage(html):
    pattern = re.compile(r'Total Data Usage.*?<p[^>]*>\s*([0-9\.,]+\s*(?:GB|MB|TB))\s*</p>', re.IGNORECASE | re.DOTALL)
    match = pattern.search(html)
    if match:
        return match.group(1).strip()
    return None


def parse_size_to_gb(size_text):
    if not size_text:
        return None
    match = re.match(r'([0-9\.,]+)\s*(GB|MB|TB)', size_text.strip(), re.IGNORECASE)
    if not match:
        return None
    value = float(match.group(1).replace(',', ''))
    unit = match.group(2).lower()
    if unit == 'gb':
        return value
    if unit == 'mb':
        return value / 1024
    if unit == 'tb':
        return value * 1024
    return None


def normalize_snapshot_name(name):
    label = Path(name).name
    while label.lower().endswith('.html'):
        label = label[:-5]
    label = label.replace('Starlink_account', '').strip(' _-.')
    return label


def parse_snapshot_period(name):
    label = normalize_snapshot_name(name)
    match = re.search(r'([A-Za-z]{3})[-_ ]+([A-Za-z]{3})', label)
    if match:
        start = match.group(1).capitalize()
        end = match.group(2).capitalize()
        if start in MONTH_NAME_TO_INDEX and end in MONTH_NAME_TO_INDEX:
            order = PERIOD_ORDER.index(start) if start in PERIOD_ORDER else MONTH_NAME_TO_INDEX[start]
            return f"{start}-{end}", order
    return label or "Unknown", 999


def parse_month_buttons(html):
    pattern = re.compile(r'<h6[^>]*>(Nov|Dec|Jan|Feb|Mar|Apr|May|Jun)</h6>', re.IGNORECASE)
    months = []
    for match in pattern.finditer(html):
        value = match.group(1).capitalize()
        if value not in months:
            months.append(value)
    return months


def extract_snapshot_rows(html, source_file=None, period=None, period_order=None):
    axis_ticks = parse_axis_labels(html)
    scale = compute_scale(axis_ticks)
    bars = parse_bar_series(html)
    visible_bars = [b for b in bars if b["fill"].lower() == "#ffffff" and "series-y_0" in b["class"] and b["height"] is not None]
    visible_bars.sort(key=lambda row: row["x"] if row["x"] is not None else 0)
    last_nonzero = None
    for idx, bar in enumerate(visible_bars):
        if bar["height"] is not None and bar["height"] > 0:
            last_nonzero = idx
    if last_nonzero is not None and len(visible_bars) - last_nonzero - 1 >= 7:
        visible_bars = visible_bars[: last_nonzero + 1]

    rows = []
    for idx, bar in enumerate(visible_bars, start=1):
        rows.append({
            "date": format_row_date(period, idx),
            "day": idx,
            "height_px": bar["height"],
            "chart_x": bar["x"],
            "period": period,
            "period_order": period_order if period_order is not None else 999,
            **({"source_file": source_file} if source_file else {}),
        })

    for row in rows:
        row["usage_gb"] = round(row["height_px"] * scale, 4)

    total_usage_text = extract_total_usage(html)
    reported_total = parse_size_to_gb(total_usage_text)
    if reported_total is not None:
        raw_total = sum(row["usage_gb"] for row in rows)
        if raw_total > 0:
            adjustment = reported_total / raw_total
            if 0.5 < adjustment < 2.0:
                scale *= adjustment
                for row in rows:
                    row["usage_gb"] = round(row["height_px"] * scale, 4)

    return rows, scale


def extract_all(html, source_file=None):
    period_label, period_order = (None, None)
    if source_file:
        period_label, period_order = parse_snapshot_period(source_file)
    rows, scale = extract_snapshot_rows(html, source_file=source_file, period=period_label, period_order=period_order)
    total_usage_text = extract_total_usage(html)
    months = parse_month_buttons(html)
    return rows, scale, total_usage_text, months


def extract_all_snapshots(root_dir=None):
    root_dir = Path(root_dir or Path(__file__).resolve().parent)
    snapshot_files = sorted(
        p for p in root_dir.glob('Starlink_account*.html')
        if p.is_file() and not any(skip in p.name.lower() for skip in ['usage_report', 'daily_usage'])
    )
    combined_rows = []
    snapshot_info = []
    for path in snapshot_files:
        period_label, period_order = parse_snapshot_period(path.name)
        html = path.read_text('utf-8', errors='ignore')
        rows, scale = extract_snapshot_rows(html, source_file=path.name, period=period_label, period_order=period_order)
        total_usage = extract_total_usage(html)
        months = parse_month_buttons(html)
        snapshot_info.append({
            "file": path.name,
            "rows": len(rows),
            "total_usage": total_usage,
            "months": months,
            "period": period_label,
            "period_order": period_order,
        })
        combined_rows.extend(rows)
    combined_rows.sort(key=lambda row: (row.get("period_order", 999), row["day"]))
    snapshot_info.sort(key=lambda item: item.get("period_order", 999))
    return combined_rows, snapshot_info


def compute_scale(ticks):
    if len(ticks) < 2:
        raise ValueError("Need at least two axis labels to compute chart scale.")
    ticks = sorted(ticks, key=lambda item: item[0])
    ratios = []
    for i in range(len(ticks)):
        value_i, y_i = ticks[i]
        for j in range(i + 1, len(ticks)):
            value_j, y_j = ticks[j]
            value_diff = value_j - value_i
            pixel_distance = abs(y_j - y_i)
            if value_diff > 0 and pixel_distance > 0:
                ratios.append(value_diff / pixel_distance)
    if not ratios:
        raise ValueError("Invalid or duplicate axis tick labels.")
    return sum(ratios) / len(ratios)


def write_csv(path, rows):
    headers = [
        "Date",
        "Usage (GB)",
        "Height (px)",
        "Chart X",
        "Billing period",
        "Snapshot source",
    ]
    with open(path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(headers)
        for row in rows:
            writer.writerow([
                row.get("date", ""),
                row.get("usage_gb", ""),
                row.get("height_px", ""),
                row.get("chart_x", ""),
                row.get("period", ""),
                row.get("source_file", ""),
            ])


def write_html_report(path, rows, total_usage_text, scale, csv_path, months):
    total_usage_calc = round(sum(row["usage_gb"] for row in rows), 4)
    date_generated = datetime.now().strftime("%Y-%m-%d %H:%M UTC")
    json_data = json.dumps(rows, indent=2)
    months_data = json.dumps(months)
    html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Starlink Daily Data Usage</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 0; padding: 24px; background: #f4f6f8; color: #111; }
    .card { background: white; border-radius: 12px; padding: 20px; box-shadow: 0 12px 30px rgba(15,23,42,.08); max-width: 900px; margin: 0 auto 24px; }
    h1 { margin-top: 0; font-size: 28px; }
    .summary { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); margin-bottom: 24px; }
    .summary div { background: #eef2ff; border-radius: 10px; padding: 16px; }
    .summary strong { display: block; margin-bottom: 8px; color: #1d4ed8; }
    .chart-wrapper { display: grid; gap: 20px; }
    .month-selector { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
    .month-button { border: 1px solid #cbd5e1; background: #fff; color: #111827; padding: 7px 12px; border-radius: 999px; cursor: pointer; transition: background 0.2s, border-color 0.2s; }
    .month-button:hover { background: #eff6ff; border-color: #93c5fd; }
    .month-button.active { background: #2563eb; color: white; border-color: #1d4ed8; }
    .selected-range { color: #1f2937; font-size: 0.95rem; margin-bottom: 8px; }
    .bar-grid { display: flex; align-items: flex-end; gap: 4px; height: 280px; padding: 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; overflow-x: auto; }
    .bar { flex: 1 1 14px; min-width: 14px; background: linear-gradient(180deg, #2563eb, #60a5fa); border-radius: 6px 6px 0 0; position: relative; }
    .bar span { position: absolute; bottom: 100%; left: 50%; transform: translateX(-50%); font-size: 11px; color: #111827; white-space: nowrap; margin-bottom: 6px; }
    table { width: 100%; border-collapse: collapse; margin-top: 20px; }
    th, td { text-align: left; padding: 12px 10px; border-bottom: 1px solid #e2e8f0; }
    th { background: #eef2ff; }
    .note { color: #475569; font-size: 0.95rem; margin-top: 16px; }
    a.button { display: inline-block; margin-top: 8px; padding: 10px 14px; background: #2563eb; color: white; border-radius: 10px; text-decoration: none; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Starlink Daily Data Usage</h1>
    <div class="summary">
      <div><strong>Total chart usage</strong><span>__TOTAL_USAGE_CALC__ GB</span></div>
      <div><strong>Reported total usage</strong><span>__TOTAL_USAGE_TEXT__</span></div>
      <div><strong>Days extracted</strong><span>__DAYS_COUNT__</span></div>
      <div><strong>Extraction time</strong><span>__DATE_GENERATED__</span></div>
    </div>
    <div class="chart-wrapper">
      <div><strong>Daily usage histogram</strong></div>
      <div class="month-selector" id="monthSelector"></div>
      <div class="selected-range" id="selectedRange">Selected billing range: <strong>None</strong></div>
      <div class="bar-grid" id="barGrid"></div>
      <div class="note">Usage values are extracted from the saved Starlink HTML chart and converted from pixel scale. Actual reported totals may vary slightly.</div>
      <div class="note">Available month tabs from snapshot: <span id="availableMonths"></span></div>
    </div>
    <div class="card" style="margin-top:24px;">
      <h2>Daily usage table</h2>
      <table>
        <thead>
          <tr><th>Day</th><th>Usage (GB)</th><th>Chart height (px)</th></tr>
        </thead>
        <tbody id="usageTable"></tbody>
      </table>
      <a class="button" href="__CSV_PATH__" download>Download CSV</a>
    </div>
  </div>
  <script>
    const rows = __JSON_DATA__;
    const months = __MONTHS_DATA__;
    const barGrid = document.getElementById('barGrid');
    const usageTable = document.getElementById('usageTable');
    const monthSelector = document.getElementById('monthSelector');
    const selectedRange = document.getElementById('selectedRange');
    const availableMonths = document.getElementById('availableMonths');
    const maxValue = Math.max(...rows.map(r => r.usage_gb));

    function renderBars() {
      barGrid.innerHTML = '';
      rows.forEach(row => {
        const bar = document.createElement('div');
        bar.className = 'bar';
        bar.style.height = `${(row.usage_gb / maxValue) * 100}%`;
        const label = document.createElement('span');
        label.textContent = `${row.day}: ${row.usage_gb.toFixed(2)} GB`;
        bar.appendChild(label);
        barGrid.appendChild(bar);
      });
    }

    function renderTable() {
      usageTable.innerHTML = '';
      rows.forEach(row => {
        const tr = document.createElement('tr');
        tr.innerHTML = `<td>${row.day}</td><td>${row.usage_gb.toFixed(4)}</td><td>${row.height_px}</td>`;
        usageTable.appendChild(tr);
      });
    }

    function renderMonthButtons() {
      monthSelector.innerHTML = '';
      const billingRanges = {
        Nov: 'Nov 17 - Dec 16',
        Dec: 'Dec 17 - Jan 16',
        Jan: 'Jan 17 - Feb 16',
        Feb: 'Feb 17 - Mar 16',
        Mar: 'Mar 17 - Apr 16',
        May: 'May 17 - Jun 16'
      };
      months.forEach((month, index) => {
        const button = document.createElement('button');
        button.className = 'month-button';
        button.type = 'button';
        button.textContent = month;
        button.addEventListener('click', () => {
          document.querySelectorAll('.month-button').forEach(btn => btn.classList.remove('active'));
          button.classList.add('active');
          const rangeLabel = billingRanges[month] || `No mapped range for ${month}`;
          selectedRange.innerHTML = `Selected billing range: <strong>${rangeLabel}</strong>`;
        });
        if (index === 0) {
          button.classList.add('active');
          selectedRange.innerHTML = `Selected billing range: <strong>${billingRanges[month] || 'Unknown'}</strong>`;
        }
        monthSelector.appendChild(button);
      });
    }

    function renderAvailableMonths() {
      if (months.length === 0) {
        availableMonths.textContent = 'None found in snapshot';
      } else {
        availableMonths.textContent = months.join(', ');
      }
    }

    renderBars();
    renderTable();
    renderMonthButtons();
    renderAvailableMonths();
  </script>
</body>
</html>
"""
    html = html.replace("__TOTAL_USAGE_CALC__", str(total_usage_calc))
    html = html.replace("__TOTAL_USAGE_TEXT__", str(total_usage_text or "N/A"))
    html = html.replace("__DAYS_COUNT__", str(len(rows)))
    html = html.replace("__DATE_GENERATED__", date_generated)
    html = html.replace("__CSV_PATH__", csv_path)
    html = html.replace("__JSON_DATA__", json_data)
    html = html.replace("__MONTHS_DATA__", months_data)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    parser = argparse.ArgumentParser(description="Extract Starlink usage from saved HTML.")
    parser.add_argument("input_html", nargs="?", default=DEFAULT_HTML_PATH,
                        help="Path to the saved Starlink HTML file or 'all' to process all Starlink_account snapshots.")
    parser.add_argument("--all", action="store_true",
                        help="Process all Starlink_account*.html snapshot files in the same folder as this script.")
    args = parser.parse_args()

    if args.all or args.input_html.lower() == "all":
        rows, snapshot_info = extract_all_snapshots()
        if not rows:
            raise RuntimeError("No daily usage bars were extracted from the saved Starlink snapshot files.")

        csv_path = Path("combined_daily_usage.csv")
        report_path = Path("combined_usage_report.html")
        months = sorted({month for info in snapshot_info for month in info["months"]},
                        key=lambda m: ["Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun"].index(m)
                        if m in ["Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun"] else 999)
        total_usage_text = "Combined snapshot extraction"

        write_csv(str(csv_path), rows)
        write_html_report(str(report_path), rows, total_usage_text, 1.0, str(csv_path), months)

        print(f"Extracted {len(rows)} daily values from {len(snapshot_info)} snapshots.")
        for info in snapshot_info:
            print(f" - {info['file']}: {info['rows']} rows, months={info['months']}")
        print(f"Wrote combined CSV: {csv_path}")
        print(f"Wrote combined HTML report: {report_path}")
        return

    input_path = Path(args.input_html)
    if not input_path.exists():
        print(f"Error: input file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    html = read_html(str(input_path))
    rows, scale, total_usage_text, months = extract_all(html, source_file=input_path.name)
    if not rows:
        raise RuntimeError("No daily usage bars were extracted from the saved Starlink page.")

    csv_path = input_path.with_name(f"{input_path.stem.lower()}_daily_usage.csv")
    report_path = input_path.with_name(f"{input_path.stem.lower()}_usage_report.html")
    write_csv(str(csv_path), rows)
    write_html_report(str(report_path), rows, total_usage_text, scale, str(csv_path), months)
    print(f"Extracted {len(rows)} daily values.")
    print(f"Wrote CSV: {csv_path}")
    print(f"Wrote HTML report: {report_path}")


if __name__ == "__main__":
    main()
