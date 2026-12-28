"""Detect axes and color geometry, then recognize isolated margin text."""
import logging
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from threading import Lock
from typing import Any

import cv2
import numpy as np

from .calibration import compute_calibration_metrics
from .schemas import (AnalyzeResponse, CalibrationAnchor, CalibrationConfig, CalibrationMetrics, ChartMetadata,
                      ChartType, PlotBox, Scale, SeriesSpec)
from .vision import Foreground, components, hex_rgb, legend_items, read_rgb, runs

_OCR_LOCK = Lock()
_LOG = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _engine() -> Any:
    try:
        from rapidocr_onnxruntime import RapidOCR
        return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    except Exception:
        _LOG.warning("OCR initialization failed", exc_info=True)
        return None


def ocr_available() -> bool:
    with _OCR_LOCK:
        return _engine() is not None


def _spines(dark: np.ndarray) -> list[tuple[int, int, int]]:
    """Project long horizontal runs. Transpose the input for vertical lines."""
    kernel = np.ones((1, max(3, dark.shape[1] // 4)), np.uint8)
    lines = cv2.morphologyEx(dark, cv2.MORPH_OPEN, kernel)
    result = []
    for a, b in runs(lines.sum(axis=1) >= kernel.size):
        if b - a > max(8, dark.shape[0] * 0.035):
            continue
        center = (a + b) // 2
        start, end = max(runs(dark[center]), key=lambda r: r[1] - r[0])
        result.append((center, start, end - 1))
    return result


@dataclass(frozen=True)
class _Spine:
    # y = slope*x + intercept, or x = slope*y + intercept for vertical lines.
    start: int
    end: int
    slope: float
    intercept: float


def _refine_spine(dark: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> _Spine | None:
    """Extend a Hough segment through supported ink and fit its centerline."""
    h, w = dark.shape
    cols = np.arange(w)
    predicted = np.rint(y1 + (cols-x1)*(y2-y1)/(x2-x1)).astype(int)
    radius = min(16, max(4, round(w*0.006)))
    rows = predicted + np.arange(-radius, radius+1)[:, None]
    band = dark[np.clip(rows, 0, h-1), cols] & ((rows >= 0) & (rows < h))
    thickness = band.sum(axis=0)
    spans = runs(thickness > 0, gap=2)
    if not spans:
        return None
    start, stop = max(spans, key=lambda span: span[1]-span[0])
    if stop-start < w*0.35:
        return None
    # Crossings and tick marks must not skew the estimate of the spine.
    valid = (cols >= start) & (cols < stop) & (thickness > 0) & (thickness <= radius)
    if valid.sum() < (stop-start)*0.8:
        return None
    center = (rows*band).sum(axis=0)[valid] / thickness[valid]
    slope, intercept = np.polyfit(cols[valid], center, 1)
    return _Spine(start, stop-1, float(slope), float(intercept))


def _tilted_frame(dark: np.ndarray) -> tuple[PlotBox, np.ndarray] | None:
    """Return a level OCR box and the rigid transform back to the scan."""
    h, w = dark.shape
    # Bound the Hough accumulator on large scans. Use original pixels for
    # the final fit so dilation cannot bias the endpoints or angle.
    scale = min(1.0, 1800/max(h, w))
    if scale*min(h, w) < 8:
        return None
    strokes = cv2.dilate(dark, np.ones((3, 3), np.uint8))
    if scale < 1:
        strokes = cv2.resize(strokes, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    size = min(strokes.shape)
    lines = cv2.HoughLinesP(strokes, 1, np.pi/720, threshold=max(20, round(size*0.23)),
                            minLineLength=round(0.35*size), maxLineGap=max(5, round(size*0.012)))
    if lines is None:
        return None
    horizontal, vertical = [], []
    limit = math.tan(math.radians(5))
    for x1, y1, x2, y2 in np.rint(lines.reshape(-1, 4)/scale).astype(int):
        dx, dy = abs(x2-x1), abs(y2-y1)
        if dx >= 0.35*w and dy <= dx*limit:
            spine = _refine_spine(dark, x1, y1, x2, y2)
            if spine and abs(spine.slope) <= limit:
                horizontal.append(spine)
        elif dy >= 0.35*h and dx <= dy*limit:
            spine = _refine_spine(dark.T, y1, x1, y2, x2)
            if spine and abs(spine.slope) <= limit:
                vertical.append(spine)
    best_area, best = 0, None
    for bottom in horizontal:
        for left in vertical:
            if abs(bottom.slope + left.slope) > 0.02:
                continue
            x = (left.intercept + left.slope*bottom.intercept) / (1-left.slope*bottom.slope)
            y = bottom.intercept + bottom.slope*x
            if abs(x-bottom.start) > w*0.06 or abs(y-left.end) > h*0.06:
                continue
            area = (bottom.end-x)*(y-left.start)
            if area <= best_area:
                continue
            angle = math.degrees(math.atan((bottom.slope-left.slope)/2))
            level = cv2.getRotationMatrix2D((w/2, h/2), angle, 1)
            origin = level @ [x, y, 1]
            right = level @ [bottom.end, bottom.slope*bottom.end+bottom.intercept, 1]
            top = level @ [left.slope*left.start+left.intercept, left.start, 1]
            x0, y0 = max(0, round(origin[0])), max(0, round(top[1]))
            x1, y1 = min(w-1, round(right[0])), min(h-1, round(origin[1]))
            if x1 > x0 and y1 > y0:
                box = PlotBox(x=x0, y=y0, width=x1-x0, height=y1-y0)
                best_area, best = area, (box, cv2.invertAffineTransform(level))
    return best


def _locate_plot(rgb: np.ndarray) -> tuple[PlotBox, bool, np.ndarray | None]:
    h, w = rgb.shape[:2]
    if min(w, h) < 8:
        raise ValueError("Image too small for chart analysis")
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    dark = (gray < 130).astype(np.uint8)
    horizontal, vertical = _spines(dark), _spines(dark.T)
    candidates = []
    for bottom, start, right in horizontal:
        for left, top, end in vertical:
            if abs(start - left) > w * 0.06 or abs(end - bottom) > h * 0.06:
                continue
            if right <= left or bottom <= top:
                continue
            # Open axes terminate at the end of each spine.
            x2 = max((x for x, a, b in vertical if abs(x-right) < w * 0.025
                      and abs(b-bottom) < 0.04*h and x > left), default=right)
            y2 = min((y for y, a, b in horizontal if abs(y-top) < h * 0.025
                      and abs(a-left) < 0.04*w and y < bottom), default=top)
            candidates.append(PlotBox(x=left, y=y2, width=x2-left, height=bottom-y2))
    if candidates:
        return max(candidates, key=lambda b: b.width * b.height), True, None
    # A rotated one-pixel spine can split its darkness across adjacent pixels.
    tilted = _tilted_frame((gray < 165).astype(np.uint8))
    if tilted is not None:
        box, to_source = tilted
        return box, True, to_source
    box = PlotBox(x=int(w*0.12), y=int(h*0.1), width=int(w*0.82), height=int(h*0.75))
    return box, False, None


def _enclosure(rgb: np.ndarray, box: PlotBox, to_source: np.ndarray | None) -> PlotBox:
    if to_source is None:
        return box
    corners = np.array([(x, y, 1) for x in (box.x, box.right) for y in (box.y, box.bottom)])
    projected = corners @ to_source.T
    x0, y0 = np.maximum(0, np.floor(projected.min(axis=0))).astype(int)
    x1, y1 = np.minimum(rgb.shape[1::-1], np.ceil(projected.max(axis=0))).astype(int)
    return PlotBox(x=int(x0), y=int(y0), width=int(x1-x0), height=int(y1-y0))


def detect_plot_box(rgb: np.ndarray) -> tuple[PlotBox, bool]:
    box, found, to_source = _locate_plot(rgb)
    return _enclosure(rgb, box, to_source), found


def parse_tick(text: str) -> float | None:
    token = text.strip().replace("−", "-").replace("–", "-").replace(" ", "")
    token = token.replace(",", "").rstrip("%％").replace("×", "*")
    power = re.fullmatch(r"(?:(-?\d+(?:\.\d+)?)\*)?10\^([+-]?\d+)", token)
    try:
        if power:
            value = float(power[1] or 1) * 10.0 ** int(power[2])
        elif re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", token):
            value = float(token)
        else:
            return None
    except (OverflowError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _restore_power(label: str, crop: np.ndarray) -> str:
    """Recover superscripts flattened by OCR without treating ordinary 100 as 10^0."""
    match = re.fullmatch(r"10([+−-]?[0-9°]+)", label.replace(" ", ""))
    if not match:
        return label
    ink = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) < 150
    h, w = ink.shape
    suffix = ink[:, int(w * 0.75):]
    if suffix[:max(1, h//3)].any() and not suffix[int(h*0.78):].any():
        return "10^" + match[1].replace("°", "0")
    return label


def _classify(foreground: Foreground, palette: list[np.ndarray]) -> ChartType:
    h, w = foreground.image.shape[:2]
    bars = blobs = 0
    edges = []
    for color in palette:
        mask = foreground.mask(hex_rgb(color), 22)
        _, stats, _ = components(mask)
        dashes = []
        for x, y, width, height, area in stats:
            if area >= 3 and width >= 2 and (width >= 2*height or area < 0.55*width*height):
                dashes.append(x)
            if area < 10:
                continue
            fill = area / (width * height)
            if width > w * 0.32 and fill < 0.65:
                return "line"
            if fill > 0.84 and height > h * 0.04 and width >= 2:
                # Signed bars share an interior zero line. Either end of
                # each filled rectangle can touch it.
                if y + height >= 0.95*h or any(
                    min(abs(y-e), abs(y+height-e)) <= max(3, h*0.01) for e in edges
                ):
                    bars += 1
                edges.extend((y, y+height))
            elif width >= w * 0.45:
                return "line"
            if 0.3 < width / height < 3:
                blobs += 1
        if len(dashes) >= 5 and np.ptp(dashes) > 0.35*w:
            return "line"
    if bars:
        return "bar"
    return "scatter" if blobs >= 2 else "line"


def _recognize(crops: list[np.ndarray], warnings: list[str]) -> list[str]:
    # Bound recognition work for busy page margins. RapidOCR pads the
    # entire recognition batch to the aspect ratio of its widest item.
    if len(crops) > 128 or any(c.shape[1] > 100*c.shape[0] for c in crops):
        warnings.append("Crowded margins. Crop to one chart or calibrate manually.")
        return [""] * len(crops)
    with _OCR_LOCK:
        engine = _engine()
        if engine is None:
            warnings.append("OCR unavailable. Enter axis values and labels manually.")
        elif crops:
            try:
                # Text detection is geometric. Only isolated text enters recognition.
                prepared = []
                for crop in crops:
                    pad = max(2, round(crop.shape[0] * 0.22))
                    prepared.append(cv2.copyMakeBorder(crop[:, :, ::-1], pad, pad, pad, pad,
                                                       cv2.BORDER_CONSTANT, value=(255,)*3))
                results, _ = engine.text_rec(prepared)
                return [s.strip() if score >= 0.45 else "" for s, score in results]
            except Exception:
                _LOG.warning("Margin recognition failed", exc_info=True)
                warnings.append("OCR failed. Check the calibration manually.")
    return [""] * len(crops)


def _text_regions(rgb: np.ndarray, box: PlotBox) -> dict[tuple[str, float], np.ndarray]:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    dark = gray < 145
    width = gray.shape[1]
    regions = {}
    # Separate labels from the thin tick marks extending past the spines.
    start = box.bottom + 3
    bottom = dark[start:].copy()
    bottom[:, :max(0, box.x-1)] = False
    bands = [(a, b) for a, b in runs(bottom.any(axis=1), 2)
             if b-a >= 5 and any(r-l >= 4 for l, r in runs(bottom[a:b].any(axis=0)))]
    for j, (a, b) in enumerate(bands[:2]):
        row = dark[start+a:start+b]
        for left, right in runs(row.any(axis=0), width if j else max(4, (b-a)//2)):
            if right-left < 3:
                continue
            key = ("xlabel", 0) if j else ("x", (left+right-1)/2)
            regions[key] = rgb[start+a:start+b, left:right]
    # Tick labels share a right edge. A vertical axis title is farther left.
    margin = dark[:, :max(0, box.x-2)].copy()
    margin[:max(0, box.y-16)] = False
    margin[box.bottom+17:] = False
    cols = [(a, b) for a, b in runs(margin.any(axis=0), 5)
            if b-a >= 4 and any(r-l >= 5 for l, r in runs(margin[:, a:b].any(axis=1)))]
    if cols:
        left, right = cols[-1]
        for a, b in runs(margin[:, left:right].any(axis=1), 2):
            mid = (a+b-1)/2
            if b-a < 5 or not box.y-5 <= mid <= box.bottom+5:
                continue
            # Minor ticks can extend into the same projection as the digits.
            glyphs = runs(margin[a:b, left:right].any(axis=0), max(2, (b-a)//3))
            lo, hi = max(glyphs, key=lambda pair: pair[1]-pair[0])
            regions["y", mid] = rgb[a:b, left+lo:left+hi]
        if len(cols) > 1:
            left, right = cols[-2]
            ink = np.flatnonzero(margin[:, left:right].any(axis=1))
            title = rgb[ink[0]:ink[-1]+1, left:right]
            regions["ylabel", 0] = np.rot90(title, -1)
    top = dark[:max(0, box.y-4), box.x:box.right]
    for a, b in runs(top.any(axis=1), 2):
        if b-a < 6:
            continue
        ink = np.flatnonzero(top[a:b].any(axis=0))
        if len(ink) > 8:
            regions["title", 0] = rgb[a:b, box.x+ink[0]:box.x+ink[-1]+1]
            break
    return regions


def _fit(ticks: list[tuple[float, float]], start: int, end: int,
         warnings: list[str], axis: str,
         diagnostics: dict[str, float | int] | None = None) -> tuple[float, float, float, float, Scale]:
    """Find a consensus, then regress measured pixels on native or log tick values."""
    best = (0, -1.0, -math.inf)
    chosen = []
    tolerance = max(2.5, abs(end-start)*0.006)
    for scale in ("linear", "log10"):
        values = [(p, math.log10(v) if scale == "log10" else v, v) for p, v in ticks
                  if scale == "linear" or v > 0]
        for (a, u, _), (b, v, _) in combinations(values, 2):
            if u == v or abs(b-a) < 2:
                continue
            errors = [abs(p-a-(t-u)/(v-u)*(b-a)) for p, t, _ in values]
            good = [tick for tick, err in zip(values, errors) if err <= tolerance]
            if len(good) < (3 if scale == "log10" else 2):
                continue
            score = (len(good), abs(good[0][0]-good[-1][0]),
                     -sum(e*e for e in errors if e <= tolerance))
            if score > best:
                best = score
                chosen, fitted_scale = good, scale
    if not chosen:
        warnings.append(f"Insufficient {axis} ticks. Using a provisional 0 to 1 scale.")
        return start, 0, end, 1, "linear"
    if best[0] < len(ticks) or best[0] == 2:
        warnings.append(f"Check {axis} calibration. Only {best[0]} consistent ticks.")
    pixels, values, _ = np.asarray(chosen, dtype=float).T
    # Center and rescale before fitting to avoid ill-conditioning for large offsets.
    t = (values - values[0]) / max(abs(values - values[0]))
    t -= t.mean()
    fitted = pixels.mean() + t * (t @ (pixels - pixels.mean()) / (t @ t))
    residual = pixels - fitted
    ss = float(residual @ residual)
    if diagnostics is not None:
        key = axis.lower()
        diagnostics[f"matched_ticks_{key}"] = len(chosen)
        diagnostics[f"rms_residual_px_{key}"] = math.sqrt(ss / len(chosen))
        diagnostics[f"r2_{key}"] = 1.0 if len(chosen) == 2 else 1 - ss / float(
            np.sum((pixels - pixels.mean())**2))
    return float(fitted[0]), chosen[0][2], float(fitted[-1]), chosen[-1][2], fitted_scale


def _axis_ticks(text: dict[tuple[str, float], str], axis: str,
                marks: np.ndarray, span: int) -> list[tuple[float, float]]:
    positions = [(a+b-1)/2 for a, b in runs(marks) if b-a < max(8, span*0.02)]
    ticks = []
    for (key, mid), label in text.items():
        if key != axis or (value := parse_tick(label)) is None:
            continue
        nearest = min(positions, key=lambda p: abs(p-mid), default=mid)
        ticks.append((nearest if abs(nearest-mid) < max(5, span*0.015) else mid, value))
    return sorted(ticks, reverse=axis == "y")


def _calibrate(rgb: np.ndarray, box: PlotBox, text: dict[tuple[str, float], str],
               kind: ChartType, warnings: list[str],
               to_source: np.ndarray | None = None) -> tuple[CalibrationConfig, list[str], CalibrationMetrics]:
    diagnostics = {}
    ink = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY) < 145
    xmarks = ink[box.bottom+2:box.bottom+6].any(axis=0)
    ymarks = ink[:, max(0, box.x-5):max(0, box.x-1)].any(axis=1)
    xt = _axis_ticks(text, "x", xmarks, box.width)
    yt = _axis_ticks(text, "y", ymarks, box.height)
    labels = [s for (key, _), s in text.items() if key == "x"]
    categorical = kind == "bar" and (len(xt) < 2 or len(xt) < len(labels) / 2)
    if categorical:
        x1, u1, x2, u2, xs = box.x, 0, box.right, 1, "linear"
        if not labels or not all(labels):
            warnings.append("Check missing category names.")
    else:
        x1, u1, x2, u2, xs = _fit(xt, box.x, box.right, warnings, "X", diagnostics)
    y1, v1, y2, v2, ys = _fit(yt, box.bottom, box.y, warnings, "Y", diagnostics)

    def anchor(x: float, y: float, value: float) -> CalibrationAnchor:
        if to_source is not None:
            x, y = to_source @ [x, y, 1]
        return CalibrationAnchor(px=float(x), py=float(y), value=value)

    config = CalibrationConfig(
        x_scale=xs, y_scale=ys, x_is_categorical=categorical,
        x1=anchor(x1, box.bottom, u1), x2=anchor(x2, box.bottom, u2),
        y1=anchor(box.x, y1, v1), y2=anchor(box.x, y2, v2),
    )
    return config, labels if categorical else [], compute_calibration_metrics(config, **diagnostics)


def _units(label: str) -> str:
    match = re.search(r"[（(]([^()（）]+)[）)]", label)
    return match[1] if match else ("%" if "%" in label else "")


def analyze(image_path: Path, image_id: str, hint: ChartType | None = None) -> AnalyzeResponse:
    rgb = read_rgb(image_path)
    box, found, to_source = _locate_plot(rgb)
    source_box = _enclosure(rgb, box, to_source)
    if to_source is not None:
        # OCR on level margins. The public box, anchors and extracted pixels
        # all remain in the original image coordinate system.
        rgb = cv2.warpAffine(rgb, to_source, rgb.shape[1::-1],
                             flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR, borderValue=(255,)*3)
    warnings = [] if found else ["Axes not found. Adjust the provisional plot box."]
    foreground = Foreground(rgb, box)
    palette = foreground.palette()
    kind = hint or _classify(foreground, palette)
    regions = _text_regions(rgb, box)
    legend = legend_items(rgb[:max(0, box.y-3)]) + foreground.legend
    for i, item in enumerate(legend):
        regions["legend", i] = item.text
    text = dict(zip(regions, _recognize(list(regions.values()), warnings)))
    for key, crop in regions.items():
        if key[0] in {"x", "y"}:
            text[key] = _restore_power(text[key], crop)
    calibration, labels, metrics = _calibrate(rgb, box, text, kind, warnings, to_source)
    names = {}
    for i, item in enumerate(legend):
        if not palette:
            break
        idx = min(range(len(palette)), key=lambda j: np.linalg.norm(palette[j]-item.rgb))
        if np.linalg.norm(palette[idx]-item.rgb) < 55:
            names[idx] = text["legend", i]
    specs = [SeriesSpec(id=f"series-{i}", name=names.get(j) or f"Series {i}",
                        color_hex=hex_rgb(palette[j]))
             for i, j in enumerate(dict.fromkeys([*names, *range(len(palette))]), 1)]
    if not specs:
        warnings.append("No distinct series colors found. Select colors manually.")
    elif len(names) < len(specs) or not all(names.values()):
        warnings.append("Some legend names were unavailable. Check series names.")
    title, xlabel, ylabel = (text.get((key, 0), "") for key in ("title", "xlabel", "ylabel"))
    if not all((title, xlabel, ylabel)):
        warnings.append("Some chart labels were not recognized.")
    metadata = ChartMetadata(title=title, x_label=xlabel, y_label=ylabel, chart_type=kind,
                             units_x=_units(xlabel), units_y=_units(ylabel))
    return AnalyzeResponse(
        image_id=image_id, plot_box=source_box, detected_chart_type=kind, metadata=metadata,
        calibration=calibration, metrics=metrics,
        detected_series=specs, category_labels=labels, warnings=warnings,
        confidence=max(0.1, 0.94 - 0.14*len(warnings) - (0 if found and specs else 0.25)),
    )
