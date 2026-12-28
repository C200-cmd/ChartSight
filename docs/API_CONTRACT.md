# ChartSight — Frozen API & Data Contract (v1)

Both `backend/` (owned by `acct1`) and `frontend/` (owned by `acct2`) MUST strictly conform to this contract.
Do not change field names, endpoint paths, or response shapes without updating both sides.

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
- When `x_is_categorical` is `true` (typical for bar charts), `x1`/`x2` still mark the horizontal span of the plot area (`value` can be `0` and `1`), while bar positions use `label` and bar index `x`.

### `CalibrationMetrics`
```json
{
  "pixels_per_unit_x": 6.2,
  "pixels_per_unit_y": 400.0,
  "axis_angle_deg": 0.0,
  "estimated_error_x": 0.0806,
  "estimated_error_y": 0.00125
}
```
- `estimated_error_x` / `estimated_error_y`: data-unit uncertainty corresponding to ±0.5 pixel quantization (for `log10`, relative error at midpoint or `null` if categorical).

### `SeriesSpec` (input for extraction)
```json
{
  "id": "series-1",
  "name": "Model A",
  "color_hex": "#2563EB",
  "tolerance": 35.0
}
```

### `ExtractedPoint`
```json
{
  "id": "pt-1",
  "px": 234.0,
  "py": 180.5,
  "x": 20.0,
  "y": 0.6738,
  "label": null,
  "confidence": 0.94,
  "manually_adjusted": false
}
```
- For bar charts: `px` is bar top center X, `py` is bar top Y, `x` is bar index (`0, 1, 2, ...`) or numeric position, `y` is calibrated bar height value, `label` is category name (e.g. `"ResNet-50"`).

### `ExtractedSeries`
```json
{
  "id": "series-1",
  "name": "Model A",
  "color_hex": "#2563EB",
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
- `chart_type`: `"line" | "bar" | "scatter"`

### `ChartProjectState` (canonical state exchanged for recalibration & exports)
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
- `language`: `"zh" | "en"`

---

## 3. REST Endpoints

### 3.1 Health Check
- `GET /api/v1/health`
- Response `200`:
```json
{
  "status": "ok",
  "version": "1.0.0",
  "ocr_available": true,
  "pdf_available": true
}
```

### 3.2 Built-in Publication-Grade Demo Charts
- `GET /api/v1/demos`
- Response `200`:
```json
{
  "demos": [
    {
      "id": "demo_line",
      "name": "双折线实验收敛曲线 (Line)",
      "chart_type": "line",
      "description": "模拟顶会论文训练收敛对比折线图（含精确真值校验）"
    },
    {
      "id": "demo_bar",
      "name": "多模型消融柱状图 (Bar)",
      "chart_type": "bar",
      "description": "模拟论文分组柱状对比图（含多系列与类别标签）"
    },
    {
      "id": "demo_scatter",
      "name": "特征相关性散点图 (Scatter)",
      "chart_type": "scatter",
      "description": "模拟实验双组散点分布图（含像素级质心反推）"
    }
  ]
}
```

- `POST /api/v1/demos/{demo_id}/load`
- Response `200`: Same shape as `UploadImageResponse` (plus optional `suggested_analysis` or caller invokes `/api/v1/analyze` next; MUST return valid `image_id`, `image_url`, `width`, `height`, `filename`, `source_type`, and optional `ground_truth_hint`).

### 3.3 Upload Image (`PNG / JPG / WebP`)
- `POST /api/v1/upload` (`multipart/form-data`, field name `file`)
- Max file size: 20 MB. Validate actual image format via Pillow.
- Response `200` (`UploadImageResponse`):
```json
{
  "image_id": "uuid-hex",
  "filename": "fig1.png",
  "width": 1200,
  "height": 800,
  "image_url": "/api/v1/images/uuid-hex",
  "source_type": "image"
}
```

### 3.4 Serve Working Chart Image
- `GET /api/v1/images/{image_id}`
- Response `200`: `image/png` binary stream (safe UUID lookup only; 404 if not found).

### 3.5 Upload & Render PDF + Crop Chart Region
- `POST /api/v1/pdf/upload` (`multipart/form-data`, field name `file`)
- Response `200`:
```json
{
  "pdf_id": "uuid-hex",
  "filename": "paper.pdf",
  "page_count": 10
}
```

- `GET /api/v1/pdf/{pdf_id}/page/{page_num}?dpi=150` (`page_num` is 1-indexed)
- Response `200`: `image/png` preview of that PDF page.

- `POST /api/v1/pdf/{pdf_id}/crop`
- Request JSON:
```json
{
  "page_num": 1,
  "dpi": 220,
  "crop": { "x": 0.1, "y": 0.2, "width": 0.8, "height": 0.45 }
}
```
  - Note: `crop` values are **normalized `[0.0, 1.0]`** relative to page width & height (if `crop` is `null`, exports full page).
- Response `200`: `UploadImageResponse` (produces a ready-to-use `image_id`!).

### 3.6 Stage 1: Hybrid Visual/Semantic Analysis (Axis, Labels, Legend, Colors)
- `POST /api/v1/analyze`
- Request JSON:
```json
{
  "image_id": "uuid-hex",
  "chart_type_hint": null
}
```
- Response `200`:
```json
{
  "image_id": "uuid-hex",
  "plot_box": { "x": 110, "y": 50, "width": 620, "height": 400 },
  "detected_chart_type": "line",
  "metadata": {
    "title": "Accuracy vs Training Epoch",
    "x_label": "Epoch",
    "y_label": "Accuracy (%)",
    "chart_type": "line",
    "units_x": "",
    "units_y": "%"
  },
  "calibration": { /* CalibrationConfig */ },
  "metrics": { /* CalibrationMetrics */ },
  "detected_series": [
    { "id": "series-1", "name": "Series 1", "color_hex": "#2563EB", "tolerance": 35.0 }
  ],
  "category_labels": [],
  "confidence": 0.86,
  "warnings": []
}
```

### 3.7 Stage 2: Traditional CV Pixel-Level Data Extraction
- `POST /api/v1/extract`
- Request JSON:
```json
{
  "image_id": "uuid-hex",
  "chart_type": "line",
  "plot_box": { "x": 110, "y": 50, "width": 620, "height": 400 },
  "calibration": { /* CalibrationConfig */ },
  "series_specs": [ /* SeriesSpec[] */ ],
  "category_labels": [],
  "options": {
    "num_samples": 25,
    "min_blob_area": 12
  }
}
```
- Response `200`:
```json
{
  "image_id": "uuid-hex",
  "metrics": { /* CalibrationMetrics */ },
  "series": [ /* ExtractedSeries[] */ ],
  "warnings": []
}
```

### 3.8 Sample Pixel Color (Eyedropper Helper)
- `POST /api/v1/sample-color`
- Request JSON: `{ "image_id": "uuid-hex", "px": 240.0, "py": 180.0, "radius": 2 }`
- Response `200`: `{ "color_hex": "#DC2626", "rgb": [220, 38, 38] }`

### 3.9 Recalibrate Points (after dragging anchors or points)
- `POST /api/v1/recalibrate`
- Request JSON:
```json
{
  "calibration": { /* CalibrationConfig */ },
  "series": [ /* ExtractedSeries[] */ ]
}
```
- Response `200`:
```json
{
  "metrics": { /* CalibrationMetrics */ },
  "series": [ /* ExtractedSeries[] with updated x, y from px, py */ ]
}
```

### 3.10 Stage 3: Multi-Purpose Export (CSV, Matplotlib, R ggplot2, Accessibility)
- `POST /api/v1/export`
- Request JSON: `ChartProjectState`
- Response `200`:
```json
{
  "csv": "series,label,x,y,px,py\n...",
  "csv_wide": "x,Model A,Model B\n...",
  "matplotlib_code": "import matplotlib.pyplot as plt\n...",
  "r_code": "library(ggplot2)\n...",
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
        "trend": "increasing"
      }
    ]
  }
}
```

---

## 4. Coordinate Calibration Math (Must Match Exactly on Backend & Frontend)

Given axis anchors `a1 = (px1, py1, v1)` and `a2 = (px2, py2, v2)` and a point `p = (px, py)`:
1. Axis direction vector `d = (px2 - px1, py2 - py1)` with squared length `len2 = dx*dx + dy*dy` (must be `> 1e-6`).
2. Normalized scalar projection along the calibrated axis:
   `t = ((px - px1) * dx + (py - py1) * dy) / len2`
3. Mapping `t` to data value:
   - If `scale == "linear"`:
     `value = v1 + t * (v2 - v1)`
   - If `scale == "log10"` (requires `v1 > 0` and `v2 > 0`):
     `log_val = log10(v1) + t * (log10(v2) - log10(v1))`
     `value = 10 ** log_val`
4. Notice this vector projection automatically handles both axis-aligned AND slightly rotated/tilted scanned paper figures!
