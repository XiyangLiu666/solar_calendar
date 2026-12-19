# Satellite Network Solar Outage Calendar

> **License** · This project uses a [custom, non-open-source license](LICENSE) for noncommercial research and teaching only. Local modifications are allowed. Commercial use or redistribution of original or modified versions requires separate prior written permission. No patent license is granted.

If you use this software in research or teaching, we encourage you to cite our paper [Constellation-Level Impacted Modeling With Characteristic Quantization for Solar Background Noise on LEO Mega-Constellations](https://doi.org/10.1109/TCOMM.2026.3729484).

[中文说明](README.md)

Identify which orbital planes and adjacent plane pairs experience solar interference in a Walker Delta constellation. Inspect the peak number of simultaneous link outages for each UTC day, with optional J2 perturbation.

![2025 calendar for Walker Delta 1600/32/1 with J2 off](preview-en.png)

## First launch

1. Install [64-bit Python](https://www.python.org/downloads/) on a desktop computer. Python 3.11 or 3.12 is recommended. Linux also needs the Python venv package and Qt desktop runtime libraries.
2. Select **Code → Download ZIP** on GitHub and extract it. Open a terminal in the folder containing `solar_calendar.py`, or run the file directly in VS Code or PyCharm.
3. On Windows run `py solar_calendar.py`. On macOS or Linux run `python3 solar_calendar.py`.

The script can run on its own. It checks for NumPy and PySide6 and reuses a compatible environment if available. Otherwise it creates a virtual environment under `.solar_calendar` in your home directory and installs dependencies with pip. Stay online for the initial download. Subsequent runs can work offline.

## Check the example

The example runs automatically. If the interface opens in Chinese, click **English** at the top right. Under **Daily details**, select **March 13, 2025**. Enable **Include J2 perturbation**, click **Calculate calendar** and inspect the same date again.

| J2 | Intra-plane IDs | Affected adjacent pairs | Peak simultaneous outages |
| --- | --- | --- | --- |
| Off (default) | 16 | 21 | 30 links |
| On | 6, 22 | 22 | 36 links |

Click **中文 / English** to switch the interface, month labels, center text, legend and export language together. Language changes reuse the current results. After changing model parameters, click **Calculate calendar** to apply them.

## Configure a constellation

| Setting | Default | Meaning |
| --- | --- | --- |
| Year | 2025 | UTC calendar year from 1900 to 2100 |
| N / P / F | 1600 / 32 / 1 | Satellite count, plane count and phase factor. Use 3–255 planes, an equal number of at least three satellites per plane and 0 ≤ F < P |
| Altitude, inclination, initial RAAN | 1110 km, 53.8°, 0° | Circular orbit altitude, inclination and initial right ascension of the ascending node |
| Avoidance angle | 3° | Angular threshold between the link line of sight and the Sun |
| Windows per orbit | 8 | Increase for finer time subdivision at a higher computational cost |
| Inter-plane strategy | MPDCS | MPDCS connects corresponding slots. MEACS selects a slot offset using equatorial geometry. NSCS dynamically selects the nearest candidate |
| Include J2 perturbation | Off | Applies first-order averaged secular corrections to RAAN and argument-of-latitude rates |

The model assumes circular orbits and omits short-period J2 terms. It does not test for Earth occultation. Choose a geometry with line of sight between linked satellites.

## Read and export results

Find a date clockwise around the rim and read inward. Click the ring for details, scroll to zoom and drag to pan.

- A **blue** arc labeled 16 indicates an affected link within plane 16.
- A **brick-red** arc labeled 1-2 indicates an affected link between planes 1 and 2.
- The **teal** ring shows a range for the daily peak. The details panel gives the exact maximum number of distinct physical links simultaneously affected.

A multi-day arc means an outage occurred on each of those days. Individual events may be brief. Plane and pair counts cannot be added to obtain the peak.

Click **Open results** to find each run under `SolarCalendar/程序结果/` in your home directory. Each run saves its JSON settings and both language versions of the PNG, SVG and daily CSV. Use **Export results** to save a copy in the current language. Use PNG for quick sharing and SVG for scalable graphics.

In `daily_planes.csv`, each row covers one UTC day. Plane IDs start at 1. The `inter_first_planes` field stores the first ID of each adjacent pair, so 32 means 32-1 in the example. The fields `intra_count` and `inter_count` count affected planes and pairs respectively. The `peak_links` field counts links.

## Troubleshooting

- If setup fails, check your connection and home directory permissions, then rerun the script. See `.solar_calendar/install.log` under your home directory. For manual setup, activate a virtual environment and run `python -m pip install -r requirements.txt` followed by `python solar_calendar.py`.
- For missing Chinese characters, install a font such as Noto Sans CJK SC and restart.
- For crowded labels, zoom in, select a date or inspect the CSV.
