import csv
import io
import json
import urllib.parse
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

from extract_starlink_usage import extract_all, extract_all_snapshots

BASE_DIR = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8000

class StarlinkHTTPRequestHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/list":
            self.handle_api_list()
            return
        if parsed.path == "/api/extract":
            self.handle_api_extract(parsed.query)
            return
        if parsed.path == "/api/csv":
            self.handle_api_csv(parsed.query)
            return

        if parsed.path in ("/", "/index.html"):
            self.path = "/webui/index.html"

        return super().do_GET()

    def handle_api_list(self):
        snapshot_files = sorted(
            p.name for p in BASE_DIR.glob("Starlink_account*.html")
            if p.is_file() and not any(skip in p.name.lower() for skip in ['usage_report', 'daily_usage'])
        )
        files = ["all", "Starlink.html"] + snapshot_files if (BASE_DIR / "Starlink.html").exists() else ["all"] + snapshot_files
        body = json.dumps({"files": files}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def rows_to_csv(self, rows):
        headers = [
            "Day",
            "Usage (GB)",
            "Height (px)",
            "Chart X",
            "Billing period",
            "Snapshot source",
        ]
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(headers)
        for row in rows:
            writer.writerow([
                row.get("day", ""),
                row.get("usage_gb", ""),
                row.get("height_px", ""),
                row.get("chart_x", ""),
                row.get("period", ""),
                row.get("source_file", ""),
            ])
        return output.getvalue().encode("utf-8")

    def handle_api_csv(self, query_string):
        params = urllib.parse.parse_qs(query_string)
        input_html = params.get("input_html", ["all"])[0]
        selected_period = params.get("period", [None])[0]

        if input_html.lower() == "all":
            rows, snapshot_info = extract_all_snapshots()
            filename = "combined_daily_usage.csv"
        else:
            input_path = BASE_DIR / input_html
            if not input_path.exists():
                self.send_error(404, "Input HTML file not found")
                return
            html = input_path.read_text("utf-8", errors="ignore")
            rows, scale, total_usage_text, months = extract_all(html, source_file=input_path.name)
            filename = f"{input_path.stem.lower()}_daily_usage.csv"

        if selected_period and selected_period.lower() != "all":
            rows = [row for row in rows if row.get("period") == selected_period]
            filename = filename.replace('.csv', f'_{selected_period}.csv')

        body = self.rows_to_csv(rows)
        self.send_response(200)
        self.send_header("Content-Type", "text/csv")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_api_extract(self, query_string):
        params = urllib.parse.parse_qs(query_string)
        input_html = params.get("input_html", ["all"])[0]

        if input_html.lower() == "all":
            rows, snapshot_info = extract_all_snapshots()
            total_usage_text = "Combined snapshot extraction"
            months = []
            scale = 1.0
            periods = [info["period"] for info in snapshot_info]
            snapshot_map = snapshot_info
        else:
            input_path = BASE_DIR / input_html
            if not input_path.exists():
                self.send_error(404, "Input HTML file not found")
                return
            html = input_path.read_text("utf-8", errors="ignore")
            rows, scale, total_usage_text, months = extract_all(html, source_file=input_path.name)
            periods = []
            if rows and rows[0].get("period"):
                periods = [rows[0].get("period")]
            snapshot_map = [{"file": input_html, "period": periods[0] if periods else None, "rows": len(rows), "months": months}]

        payload = {
            "input_html": input_html,
            "rows": rows,
            "scale": scale,
            "total_usage_text": total_usage_text,
            "months": months,
            "periods": periods,
            "snapshot_info": snapshot_map,
            "billing_ranges": {
                "Nov": "Nov 17 - Dec 16",
                "Dec": "Dec 17 - Jan 16",
                "Jan": "Jan 17 - Feb 16",
                "Feb": "Feb 17 - Mar 16",
                "Mar": "Mar 17 - Apr 16",
                "Apr": "Apr 17 - May 16",
                "May": "May 17 - Jun 16",
                "Jun": "Jun 17 - Jul 16"
            }
        }

        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run(server_address=(HOST, PORT)):
    httpd = HTTPServer(server_address, StarlinkHTTPRequestHandler)
    print(f"Serving WebUI at http://{server_address[0]}:{server_address[1]}")
    print("Use the input file field to load a saved HTML snapshot.")
    httpd.serve_forever()


if __name__ == "__main__":
    run()
