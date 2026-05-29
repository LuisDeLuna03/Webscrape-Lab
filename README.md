# Starlink Usage Extraction

This repository extracts daily Starlink data usage from saved Starlink account HTML snapshot files.
It includes the generated CSV output file `combined_daily_usage.csv` so your submission is ready to review.

## Files

- `extract_starlink_usage.py`: Python scraper for saved Starlink account HTML snapshots.
- `app.py`: Local HTTP server and API backend for the WebUI.
- `webui/index.html`: Browser frontend for snapshot selection and chart display.
- `combined_daily_usage.csv`: Combined daily usage output generated from all `Starlink_account*.html` snapshots.
- `combined_usage_report.html`: Generated HTML report for the combined extraction.
- `requirements.txt`: Dependency summary for reproducing the project.
- `Starlink_account_*.html`: Saved Starlink snapshot input files.

## Requirements

- Python 3.10 or newer
- No external packages are required; the project uses only the Python standard library

## Installation

1. Clone or copy the repository.
2. Confirm Python 3 is installed:
   ```bash
   python --version
   ```
3. No pip install step is required.

## Usage

- Extract a single snapshot:
  ```bash
  python extract_starlink_usage.py "Starlink_account_Apr-May.html"
  ```

- Extract all snapshots and generate `combined_daily_usage.csv`:
  ```bash
  python extract_starlink_usage.py --all
  ```

- Start the local WebUI:
  ```bash
  python app.py
  ```

  Then open in your browser:
  ```bash
  http://127.0.0.1:8000
  ```

## Notes

- The extraction script reads saved HTML snapshots and converts chart bar pixel heights into daily usage values.
- `combined_daily_usage.csv` is included in this repository as the final CSV output.
- To regenerate the CSV and HTML report, run `python extract_starlink_usage.py --all`.
