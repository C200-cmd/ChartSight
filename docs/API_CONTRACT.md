# ChartSight — Frozen API & Data Contract (v2.0)

Both `backend/` (owned by `acct1`) and `frontend/` (owned by `acct2`) MUST strictly conform to this v2.0 contract.
All v2.0 additions are strictly typed and backward-compatible with v1.0 payloads via sensible defaults.

---

## 1. Base URL & CORS
- Backend runs on `http://127.0.0.1:8000`
- Frontend Vite dev server runs on `http://127.0.0.1:5173` and proxies `/api` -> `http://127.0.0.1:8000`
- Backend MUST enable CORS for `http://127.0.0.1:5173` and `http://localhost:5173`

---

## 2. Core Data Models (JSON)

### `PixelPoint`
```json
{ "px": 120.5, "py": 450.0 }
```

### `CalibrationAnchor`
```json
{ "px": 120.5, "py": 450.0, "value": 0.0 }
```

### `PlotBox`
```json
{ "x": 110, "y": 50, "width": 620, "height": 400 }
```

### `Crop` (normalized `[0, 1]` PDF page region)
```json
{ "x": 0.1, "y": 0.2, "width": 0.8, "height": 0.45 }
```

### `CalibrationConfig`
```json
{
  "x_scale": "linear",
  "y_scale": "linear",
  "x_is_categorical": false,
  "x1": { "px": 110.0, "py": 450.0, "value": 0.0 },
  "x2": { "px": 730.0, "py": 450.0, "value": 100.0 },
  "y1": { "px": 110.0, "py": 450.0, "value": 0.0 },
  "y2": { "px": 110.0, "py": 50.0, "value": 1.0 }
}
```
- `x_scale`, `y_scale`: `"linear" | "log10"`
- When `x_is_categorical` is `true`, `x1.value == x2.value` is allowed; only X pixel separation (`> 0.001 px`) is required.

### `CalibrationMetrics` (v2.0 includes optional multi-tick RMS & R² diagnostics)
```json
{
  "pixels_per_unit_x": 6.2,
  "pixels_per_unit_y": 400.0,
  "axis_angle_deg": 0.0,
  "estimated_error_x": 0.0806,
  "estimated_error_y": 0.00125,
  "rms_residual_px_x": 0.24,
  "rms_residual_px_y": 0.19,
  "r2_x": 0.99998,
  "r2_y": 0.99999,
  "matched_ticks_x": 6,
  "matched_ticks_y": 7
}
```
- `rms_residual_px_x`, `rms_residual_px_y`, `r2_x`, `r2_y`, `matched_ticks_x`, `matched_ticks_y` default to `null` / `0` when computed purely from 2 manual anchors (populated during `/api/v1/analyze` when ≥ 2 or ≥ 3 OCR ticks are matched!).

### `SeriesSpec` (input for extraction)
```json
{
  "id": "series-1",
  "name": "Model A",
  "color_hex": "#0072B2",
  "tolerance": 35.0
}
```
- Note: `color_hex` may ALSO be a dark/monochrome/grayscale color (e.g. `#1F2937`, `#000000`, `#4B5563`) for grayscale/black-and-white publication charts!

### `ExtractedPoint` (v2.0 adds optional pixel-calibrated error bar bounds!)
```json
{
  "id": "pt-1",
  "px": 234.0,
  "py": 180.5,
  "x": 20.0,
  "y": 0.6738,
  "label": null,
  "confidence": 0.94,
  "manually_adjusted": false,
  "y_err_low": null,
  "y_err_high": null,
  "py_err_low": null,
  "py_err_high": null
}
```
- Error bar semantics (when present):
  - `y_err_low`: lower data value bound (i.e. `y - err_minus`, so `y_err_low <= y`), mapped from pixel `py_err_low` (the lower cap pixel, which has larger `py` on standard upward Y axes).
  - `y_err_high`: upper data value bound (i.e. `y + err_plus`, so `y_err_high >= y`), mapped from pixel `py_err_high` (the upper cap pixel, which has smaller `py` on standard upward Y axes).
  - When no error bar is detected for a point, all 4 error fields are `null` (NEVER fabricate error bars!).

### `ExtractedSeries`
```json
{
  "id": "series-1",
  "name": "Model A",
  "color_hex": "#0072B2",
  "points": [ /* ExtractedPoint[] */ ]
}
```

### `ChartMetadata`
```json
{
  "title": "Accuracy vs Training Epoch",
  "x_label": "Epoch",
  "y_label": "Accuracy (%)",
  "chart_type": "line",
  "units_x": "",
  "units_y": "%"
}
```

### `ChartProjectState`
```json
{
  "image_id": "abc123",
  "metadata": { /* ChartMetadata */ },
  "calibration": { /* CalibrationConfig */ },
  "metrics": { /* CalibrationMetrics | null */ },
  "series": [ /* ExtractedSeries[] */ ],
  "language": "zh"
}
```

---

## 3. REST Endpoints

### 3.1 Health Check
- `GET /api/v1/health`
- Response `200`:
```json
{
  "status": "ok",
  "version": "2.0.0",
  "ocr_available": true,
  "pdf_available": true
}
```

### 3.2 Built-in Publication-Grade Demo Charts (5 Demos)
- `GET /api/v1/demos`
- Response `200`: `{ "demos": Demo[] }` with 5 demos:
  1. `demo_line` (`"line"`) — Dual-series convergence curve
  2. `demo_bar` (`"bar"`) — Multi-model grouped ablation bar chart
  3. `demo_scatter` (`"scatter"`) — Dual-group correlation scatter plot
  4. `demo_error_bar` (`"bar"`) — Grouped bar chart with authentic SD error bars
  5. `demo_log_mono` (`"line"`) — Monochrome / dashed log-scale physics decay curve (`10^0` to `10^3` Y axis, black solid & dark-gray dashed traces)

- `POST /api/v1/demos/{demo_id}/load`
- Response `200`: `UploadImageResponse`

### 3.3 Upload Image & Serve Image
- `POST /api/v1/upload` (`multipart/form-data`, field `file`, max 20 MB, PNG/JPEG/WebP, max 24 MP) -> `UploadImageResponse`
- `GET /api/v1/images/{image_id}` -> `image/png`

### 3.4 PDF Upload, Render, Auto Figure Region Suggestions, and Crop
- `POST /api/v1/pdf/upload` -> `UploadPDFResponse`
- `GET /api/v1/pdf/{pdf_id}/page/{page_num}?dpi=150` -> `image/png`
- **`GET /api/v1/pdf/{pdf_id}/page/{page_num}/regions`** (NEW in v2.0!)
  - Detects candidate chart/figure bounding boxes on the given PDF page using layout/contour/graphics heuristics.
  - Response `200`:
  ```json
  {
    "pdf_id": "uuid-hex",
    "page_num": 1,
    "regions": [
      { "id": "fig-1", "label": "Figure 1", "crop": { "x": 0.08, "y": 0.12, "width": 0.84, "height": 0.36 }, "confidence": 0.88 }
    ]
  }
  ```
- `POST /api/v1/pdf/{pdf_id}/crop` -> `UploadImageResponse`

### 3.5 Stage 1: Hybrid Visual/Semantic Analysis
- `POST /api/v1/analyze`
- Request: `{ "image_id": "...", "chart_type_hint": null }`
- Response `200`: `AnalyzeResponse` (same v1 shape, with v2 `metrics` including `rms_residual_px_*`, `r2_*`, `matched_ticks_*`, and monochrome dark-ink fallback when no chromatic curves exist!)

### 3.6 Stage 2: Traditional CV Pixel-Level Extraction
- `POST /api/v1/extract`
- Request JSON:
```json
{
  "image_id": "uuid-hex",
  "chart_type": "bar",
  "plot_box": { "x": 110, "y": 50, "width": 620, "height": 400 },
  "calibration": { /* CalibrationConfig */ },
  "series_specs": [ /* SeriesSpec[] */ ],
  "category_labels": [],
  "options": {
    "num_samples": 25,
    "min_blob_area": 12,
    "extract_error_bars": true,
    "bridge_dashed_gaps": true
  }
}
```
  - `extract_error_bars` (default `true`): Detect vertical error-bar whiskers & caps on bar/scatter/line points when clearly present; strictly leave `null` when absent.
  - `bridge_dashed_gaps` (default `true`): Allow `extract_line` to trace dashed/dotted curves cleanly across short dash gaps.
- Response `200`: `ExtractResponse` (`image_id`, `metrics`, `series`, `warnings`)

### 3.7 Sample Pixel Color & Recalibrate
- `POST /api/v1/sample-color` -> `{ "color_hex": "#1F2937", "rgb": [31, 41, 55] }`
- `POST /api/v1/recalibrate` -> Recalibrates `(x, y)` AND `(y_err_low, y_err_high)` from `(px, py)` and `(py_err_low, py_err_high)` when present!

### 3.8 Stage 3: Multi-Purpose Export (v2.0 adds LaTeX PGFPlots, Provenance JSON, Rich Statistics)
- `POST /api/v1/export`
- Request JSON: `ChartProjectState`
- Response `200`:
```json
{
  "csv": "series,label,x,y,y_err_low,y_err_high,px,py\n...",
  "csv_wide": "x,Model A,Model B\n...",
  "matplotlib_code": "import matplotlib.pyplot as plt\n...",
  "r_code": "library(ggplot2)\n...",
  "latex_pgfplots_code": "% Requires \\usepackage{pgfplots}\n\\begin{tikzpicture}...",
  "provenance_json": "{\n  \"schema\": \"chartsight-provenance/v2\", ...\n}",
  "accessibility": {
    "short_alt": "...",
    "long_description_md": "...",
    "aria_html": "<figure>...</figure>",
    "speech_script": "...",
    "statistics": [
      {
        "series_id": "series-1",
        "series_name": "Model A",
        "count": 20,
        "min_y": 0.42,
        "max_y": 0.94,
        "mean_y": 0.78,
        "median_y": 0.81,
        "std_y": 0.15,
        "slope": 0.0052,
        "pearson_r": 0.94,
        "peak_x": 98.0,
        "peak_y": 0.94,
        "trough_x": 0.0,
        "trough_y": 0.42,
        "has_error_bars": false,
        "trend": "increasing"
      }
    ]
  }
}
```
- Note on `csv`: When NO point in any series has error bars, `csv` uses header `series,label,x,y,px,py` (backward compatible); when ANY point has `y_err_low` or `y_err_high`, `csv` includes `series,label,x,y,y_err_low,y_err_high,px,py`!

---

## 4. Coordinate Calibration Math (Unchanged Core + Error-Bar Projection)
- Same exact vector projection for `(px, py) -> (x, y)` as v1.0.
- For error bars: given `py_err_high` and `py_err_low` at horizontal pixel `px`, project `(px, py_err_high)` and `(px, py_err_low)` along the Y axis vector to obtain calibrated `y_err_high` and `y_err_low` (ordering `y_err_low = min(...)`, `y_err_high = max(...)`).
