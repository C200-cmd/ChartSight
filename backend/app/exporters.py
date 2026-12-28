"""Tabular, reproducible plotting and accessible representations of one state."""
import csv
import hashlib
import io
import json
from html import escape
from statistics import correlation, fmean, linear_regression, median, stdev

from .calibration import compute_calibration_metrics
from .schemas import (Accessibility, ChartProjectState, ExtractedPoint, ExtractedSeries,
                      SeriesStatistics)


def _has_bounds(p: ExtractedPoint) -> bool:
    return p.y_err_low is not None or p.y_err_high is not None


def _has_errors(state: ChartProjectState) -> bool:
    return any(_has_bounds(p) for s in state.series for p in s.points)


def export_csv(state: ChartProjectState) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    errors = _has_errors(state)
    columns = ["y_err_low", "y_err_high"] if errors else []
    writer.writerow(["series", "label", "x", "y", *columns, "px", "py"])
    for s in state.series:
        for p in s.points:
            bounds = [p.y_err_low, p.y_err_high] if errors else []
            writer.writerow([s.name, p.label, p.x, p.y, *bounds, p.px, p.py])
    return output.getvalue()


def export_provenance_json(state: ChartProjectState, csv_text: str | None = None) -> str:
    if csv_text is None:
        csv_text = export_csv(state)
    count = sum(len(s.points) for s in state.series)
    manual = sum(p.manually_adjusted for s in state.series for p in s.points)
    metrics = state.metrics or compute_calibration_metrics(state.calibration)
    record = {
        "schema": "chartsight-provenance/v2",
        "image_id": state.image_id,
        "chart_type": state.metadata.chart_type,
        "calibration": state.calibration.model_dump(),
        "metrics": metrics.model_dump(),
        "series_count": len(state.series),
        "total_points": count,
        "manually_adjusted_points": manual,
        "manual_verification_ratio": manual / count if count else 0.0,
        "has_error_bars": _has_errors(state),
        "csv_sha256": hashlib.sha256(csv_text.encode("utf-8")).hexdigest(),
    }
    return json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False)


def _category(p: ExtractedPoint) -> str:
    return p.label or f"{p.x:g}"


def _categories(state: ChartProjectState) -> list[str]:
    points = sorted((p for s in state.series for p in s.points), key=lambda p: p.x)
    return list(dict.fromkeys(map(_category, points)))


def export_csv_wide(state: ChartProjectState) -> str:
    categorical = state.calibration.x_is_categorical
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["label" if categorical else "x", *(s.name for s in state.series)])
    # Preserve multiple observations at a shared x, e.g. vertical scatter groups.
    groups: dict[float | str, list[list[float]]] = {}
    for i, s in enumerate(state.series):
        for p in s.points:
            key = _category(p) if categorical else round(p.x, 6)
            if key not in groups:
                groups[key] = [[] for _ in state.series]
            groups[key][i].append(p.y)
    for key in (_categories(state) if categorical else sorted(groups)):
        cols = groups[key]
        for row in range(max(map(len, cols))):
            writer.writerow([key, *(col[row] if row < len(col) else "" for col in cols)])
    return output.getvalue()


def _offsets(p: ExtractedPoint) -> tuple[float | None, float | None]:
    lower = p.y - p.y_err_low if p.y_err_low is not None else None
    upper = p.y_err_high - p.y if p.y_err_high is not None else None
    if (lower is not None and lower < 0) or (upper is not None and upper < 0):
        raise ValueError("Error bounds must bracket the observation")
    return lower, upper


def _mpl_errors(points: list[ExtractedPoint]) -> str:
    if not any(_has_bounds(p) for p in points):
        return ""
    # NaN suppresses the entire whisker at observations without a complete
    # pair. One-sided measurements are drawn separately, with just one cap.
    pairs = [_offsets(p) for p in points]
    rows = [", ".join(repr(pair[i]) if None not in pair else "float('nan')" for pair in pairs)
            for i in range(2)]
    return f", yerr=[[{rows[0]}], [{rows[1]}]], capsize=4, ecolor='#111827'"


def export_matplotlib(state: ChartProjectState) -> str:
    meta, c = state.metadata, state.calibration
    code = ["import matplotlib.pyplot as plt", "",
            "plt.rcParams.update({'text.parse_math': False, 'axes.spines.top': False,",
            "                     'axes.spines.right': False, 'font.size': 10, 'lines.linewidth': 1.6,",
            "                     'axes.prop_cycle': plt.cycler(color=['#0072B2', '#D55E00', '#009E73', '#CC79A7'])})",
            "fig, ax = plt.subplots(figsize=(7.2, 4.4), dpi=150)",
            "ax.set_axisbelow(True)", "ax.grid(axis='y', color='#DCE1E6', linewidth=0.6)"]
    categories = _categories(state) if c.x_is_categorical else []
    indices = {name: i for i, name in enumerate(categories)}
    n = max(1, len(state.series))
    for i, s in enumerate(state.series):
        x = [indices[_category(p)] if c.x_is_categorical else p.x for p in s.points]
        y = [p.y for p in s.points]
        style = f"label={s.name!r}, color={s.color_hex!r}"
        errors = _mpl_errors(s.points)
        if meta.chart_type == "bar":
            width = 0.8 / n
            x = [v + (i - (n-1)/2)*width for v in x]
            code.append(f"ax.bar({x!r}, {y!r}, width={width!r}, {style}{errors})")
        elif errors:
            fmt = "-" if meta.chart_type == "line" else "o"
            code.append(f"ax.errorbar({x!r}, {y!r}, fmt={fmt!r}, {style}{errors})")
        else:
            method = "plot" if meta.chart_type == "line" else "scatter"
            code.append(f"ax.{method}({x!r}, {y!r}, {style})")
        for pos, p in zip(x, s.points):
            if (p.y_err_low is None) != (p.y_err_high is None):
                end = p.y_err_low if p.y_err_low is not None else p.y_err_high
                code.append(f"ax.vlines({pos!r}, {p.y!r}, {end!r}, color='#111827')")
                code.append(f"ax.plot({pos!r}, {end!r}, '_', ms=8, color='#111827')")
    if c.x_is_categorical:
        code.append(f"ax.set_xticks(range({len(categories)}), {categories!r})")
    elif c.x_scale == "log10":
        code.append("ax.set_xscale('log')")
    if c.y_scale == "log10":
        code.append("ax.set_yscale('log')")
    code.extend([f"ax.set_title({meta.title!r})", f"ax.set_xlabel({meta.x_label!r})",
                 f"ax.set_ylabel({meta.y_label!r})"])
    if state.series:
        code.append("ax.legend(frameon=False)")
    return "\n".join([*code, "fig.tight_layout()", "plt.show()", ""])


def _r(value: str) -> str:
    # R does not allow NUL inside character strings.
    return json.dumps(value.replace("\x00", "\ufffd"), ensure_ascii=False)


def _vector(values: list[str], empty: str = "character(0)") -> str:
    return "c(" + ", ".join(values) + ")" if values else empty


def export_r_ggplot2(state: ChartProjectState) -> str:
    meta, c = state.metadata, state.calibration
    rows = [(i, p) for i, s in enumerate(state.series, 1) for p in s.points]
    names = _vector([_r(s.name) for s in state.series])
    colors = _vector([_r(s.color_hex) for s in state.series])
    ids = _vector([str(i) for i, _ in rows], "integer(0)")
    xs = _vector([_r(_category(p)) if c.x_is_categorical else repr(p.x) for _, p in rows],
                 "character(0)" if c.x_is_categorical else "numeric(0)")
    ys = _vector([repr(p.y) for _, p in rows], "numeric(0)")
    if c.x_is_categorical:
        levels = _vector([_r(name) for name in _categories(state)])
        xs = f"factor({xs}, levels = {levels})"
    code = ["library(ggplot2)", f"df <- data.frame(x = {xs}, y = {ys},"]
    errors = _has_errors(state)
    if errors:
        for column, field in [("ymin", "y_err_low"), ("ymax", "y_err_high")]:
            values = [getattr(p, field) for _, p in rows]
            v = _vector([repr(value) if value is not None else "NA_real_" for value in values])
            code.append(f"                 {column} = {v},")
    code.append(f"                 series = factor({ids}, levels = seq_len({len(state.series)})))")
    aesthetic = "fill" if meta.chart_type == "bar" else "colour"
    geom = {"line": "geom_line()", "scatter": "geom_point(size = 3)",
            "bar": "geom_col(position = position_dodge(0.9))"}[meta.chart_type]
    layers = [f"ggplot(df, aes(x = x, y = y, group = series, {aesthetic} = series))", geom,
              f"scale_{aesthetic}_manual(values = {colors}, labels = {names}, drop = FALSE)"]
    if errors:
        layers.append("geom_errorbar(aes(ymin = ymin, ymax = ymax), width = 0.2, "
                      "position = position_dodge(0.9))")
        if any((p.y_err_low is None) != (p.y_err_high is None) for _, p in rows):
            layers.append("geom_linerange(aes(ymin = ifelse(is.na(ymax), ymin, y), "
                          "ymax = ifelse(is.na(ymin), ymax, y)), position = position_dodge(0.9))")
    if not c.x_is_categorical and c.x_scale == "log10":
        layers.append("scale_x_log10()")
    if c.y_scale == "log10":
        layers.append("scale_y_log10()")
    layers.extend([f"labs(title = {_r(meta.title)}, x = {_r(meta.x_label)}, "
                   f"y = {_r(meta.y_label)}, {aesthetic} = NULL)", "theme_classic()"])
    return "\n".join([*code, "p <- " + " +\n  ".join(layers), "print(p)", ""])


_TEX_ESCAPES = {**{c: "\\" + c for c in "%_&#{}$"},
                "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
                "\\": r"\textbackslash{}"}


def _tex(label: str) -> str:
    return "".join(_TEX_ESCAPES.get(c, c) if c.isprintable() else " " for c in label)


def export_latex_pgfplots(state: ChartProjectState) -> str:
    meta, c = state.metadata, state.calibration
    code = [r"% Requires \usepackage{pgfplots}\pgfplotsset{compat=1.18}"]
    for i, s in enumerate(state.series):
        code.append(rf"\definecolor{{chartseries{i}}}{{HTML}}{{{s.color_hex[1:].upper()}}}")
    options = ["axis lines=left", "ymajorgrids", "grid style={gray!20}",
               "legend style={draw=none}", f"title={{{_tex(meta.title)}}}",
               f"xlabel={{{_tex(meta.x_label)}}}", f"ylabel={{{_tex(meta.y_label)}}}"]
    indices = {}
    if c.x_is_categorical:
        indices = {name: i for i, name in enumerate(_categories(state))}
        ticks = ",".join(map(str, indices.values()))
        labels = ",".join("{" + _tex(name) + "}" for name in indices)
        options.extend(["xtick={" + ticks + "}", "xticklabels={" + labels + "}"])
    elif c.x_scale == "log10":
        options.append("xmode=log")
    if c.y_scale == "log10":
        options.append("ymode=log")
    if meta.chart_type == "bar":
        options.extend(["ybar", "enlarge x limits=0.2"])
    code.extend([r"\begin{tikzpicture}", r"\begin{axis}[", "  " + ",\n  ".join(options), "]"])
    for i, s in enumerate(state.series):
        style = {"bar": f"fill=chartseries{i}", "scatter": "only marks",
                 "line": "thick, no marks"}[meta.chart_type]
        opts = f"color=chartseries{i}, {style}"
        if any(_has_bounds(p) for p in s.points):
            opts += ", error bars/.cd, y dir=both, y explicit"
        code.append(r"\addplot+[" + opts + "] coordinates {")
        for p in s.points:
            x = indices[_category(p)] if c.x_is_categorical else p.x
            coord = f"  ({x},{p.y})"
            minus, plus = _offsets(p)
            if plus is not None:
                coord += f" += (0,{plus})"
            if minus is not None:
                coord += f" -= (0,{minus})"
            code.append(coord)
        code.extend(["};", r"\addlegendentry{" + _tex(s.name) + "}"])
    return "\n".join([*code, r"\end{axis}", r"\end{tikzpicture}", ""])


def _statistics(s: ExtractedSeries, categorical: bool) -> SeriesStatistics:
    points = sorted(s.points, key=lambda p: p.x)
    xs, ys = [p.x for p in points], [p.y for p in points]
    peak = max(points, key=lambda p: p.y, default=None)
    trough = min(points, key=lambda p: p.y, default=None)
    slope = pearson_r = None
    if not categorical and len(points) >= 3 and min(xs) < max(xs) and min(ys) < max(ys):
        slope = linear_regression(xs, ys).slope
        pearson_r = correlation(xs, ys)
    up = any(a < b for a, b in zip(ys, ys[1:]))
    down = any(a > b for a, b in zip(ys, ys[1:]))
    if up and down:
        trend = "fluctuating"
    elif up:
        trend = "increasing"
    elif down:
        trend = "decreasing"
    else:
        trend = "stable"
    return SeriesStatistics(series_id=s.id, series_name=s.name, count=len(ys),
                            std_y=stdev(ys) if len(ys) >= 2 else None,
                            slope=slope, pearson_r=pearson_r,
                            peak_x=peak.x if peak else None, peak_y=peak.y if peak else None,
                            trough_x=trough.x if trough else None, trough_y=trough.y if trough else None,
                            has_error_bars=any(_has_bounds(p) for p in points),
                            min_y=min(ys, default=None), max_y=max(ys, default=None),
                            mean_y=fmean(ys) if ys else None,
                            median_y=median(ys) if ys else None, trend=trend)


def _precision(error: float | None, scale: str, zh: bool) -> str:
    if error is None:
        return "分类" if zh else "categorical"
    if scale == "log10":
        return f"±{error:.3%}" + ("（对数，相对误差）" if zh else " (log10, relative)")
    return f"±{error:.4g}" + ("（线性）" if zh else " (linear)")


def _table(state: ChartProjectState, title: str, summary: str) -> str:
    zh = state.language == "zh"
    m = state.metadata
    headings = ["系列" if zh else "Series", m.x_label or "X", m.y_label or "Y"]
    errors = _has_errors(state)
    if errors:
        headings.extend(["y_err_low", "y_err_high"])
    parts = [f'<figure lang="{state.language}" aria-describedby="chart-summary">',
             f'<figcaption id="chart-summary">{escape(summary)}</figcaption>',
             f"<table><caption>{escape(title)}</caption><thead><tr>"]
    parts.extend(f'<th scope="col">{escape(h)}</th>' for h in headings)
    parts.append("</tr></thead><tbody>")
    for s in state.series:
        for p in s.points:
            x = p.label or f"{p.x:.8g}"
            parts.append(f'<tr><th scope="row">{escape(s.name)}</th>'
                         f'<td>{escape(x)}</td><td>{p.y:.8g}</td>')
            if errors:
                for value in (p.y_err_low, p.y_err_high):
                    parts.append("<td></td>" if value is None else f"<td>{value:.8g}</td>")
            parts.append("</tr>")
    return "".join([*parts, "</tbody></table></figure>"])


def export_accessibility(state: ChartProjectState) -> Accessibility:
    zh = state.language == "zh"
    m, c = state.metadata, state.calibration
    metrics = state.metrics or compute_calibration_metrics(c)
    stats = [_statistics(s, c.x_is_categorical) for s in state.series]
    active = [s for s in stats if s.count]
    title = m.title or ("未命名图表" if zh else "Untitled chart")
    x, y = m.x_label or "X", m.y_label or "Y"
    chart = {"line": ("折线图", "Line chart"), "bar": ("柱状图", "Bar chart"),
             "scatter": ("散点图", "Scatter plot")}[m.chart_type][0 if zh else 1]
    xp = _precision(metrics.estimated_error_x, c.x_scale, zh)
    yp = _precision(metrics.estimated_error_y, c.y_scale, zh)
    n = len(stats)
    if zh:
        headings = ["概览", "坐标轴与校准精度", "各系列结果与趋势", "系列对比"]
        overview = f"{title}。{chart}，共 {n} 个系列。横轴为{x}，纵轴为{y}。"
        precision = f"按 ±0.5 像素估计的量化误差为横轴 {xp}，纵轴 {yp}。"
        comparison = "至少需要两个有数据的系列才能比较。"
    else:
        headings = ["Overview", "Axes & Calibration Precision", "Per-Series Findings & Trends",
                    "Cross-Series Comparison"]
        overview = f"{title}. {chart} with {n} series. Horizontal axis: {x}. Vertical axis: {y}."
        precision = f"Quantization at ±0.5 px gives an X error of {xp} and a Y error of {yp}."
        comparison = "Comparison requires two series with data."
    for axis in ("x", "y"):
        rms = getattr(metrics, f"rms_residual_px_{axis}")
        r2 = getattr(metrics, f"r2_{axis}")
        count = getattr(metrics, f"matched_ticks_{axis}")
        details = []
        if count:
            details.append(f"{count} 个刻度" if zh else f"{count} ticks")
        if rms is not None:
            details.append(f"RMS = {rms:.5g} px")
        if r2 is not None:
            details.append(f"R² = {r2:.9g}")
        if details:
            precision += (f" {axis.upper()} 轴拟合（{'，'.join(details)}）。" if zh else
                          f" {axis.upper()} fit ({', '.join(details)}).")
    trends = {"increasing": "上升", "decreasing": "下降", "stable": "平稳", "fluctuating": "波动"}
    findings = []
    for s, series in zip(stats, state.series):
        name = s.series_name
        if not s.count:
            findings.append(f"{name} 暂无数据。" if zh else f"{name} has no observations.")
            continue
        elif zh:
            findings.append(f"{name} 有 {s.count} 个点，趋势{trends[s.trend]}。"
                            f"最小值 {s.min_y:.5g}，最大值 {s.max_y:.5g}，"
                            f"均值 {s.mean_y:.5g}，中位数 {s.median_y:.5g}。")
        else:
            article = "an" if s.trend == "increasing" else "a"
            findings.append(f"{name} has {s.count} points with {article} {s.trend} trend. "
                            f"Values range from {s.min_y:.5g} to {s.max_y:.5g}, "
                            f"with mean {s.mean_y:.5g} and median {s.median_y:.5g}.")
        peak = f"({s.peak_x:.5g}, {s.peak_y:.5g})"
        trough = f"({s.trough_x:.5g}, {s.trough_y:.5g})"
        findings[-1] += (f"峰值位于 {peak}，谷值位于 {trough}。" if zh else
                         f" The peak is at {peak} and the trough at {trough}.")
        if s.std_y is not None:
            findings[-1] += (f"样本标准差为 {s.std_y:.5g}。" if zh else
                             f" Sample SD is {s.std_y:.5g}.")
        if s.pearson_r is not None:
            findings[-1] += (f"Pearson r = {s.pearson_r:.5g}，斜率为 {s.slope:.5g}。" if zh else
                             f" Pearson r = {s.pearson_r:.5g} and slope = {s.slope:.5g}.")
        if s.has_error_bars:
            bounds = [v for p in series.points for v in (p.y_err_low, p.y_err_high) if v is not None]
            findings[-1] += (f"观测到的误差棒端点范围为 {min(bounds):.5g} 至 {max(bounds):.5g}。"
                             if zh else f" Observed error-bar endpoints range from {min(bounds):.5g}"
                             f" to {max(bounds):.5g}.")
    if len(active) >= 2:
        ranked = sorted(active, key=lambda s: s.mean_y)
        lo, hi = ranked[0], ranked[-1]
        diff = hi.mean_y - lo.mean_y
        if diff == 0:
            comparison = "各系列均值相同。" if zh else "All series have the same mean."
        elif zh:
            comparison = f"{hi.series_name} 的均值最高，比最低的 {lo.series_name} 高 {diff:.5g}。"
        else:
            comparison = (f"{hi.series_name} has the highest mean, {diff:.5g} above "
                          f"{lo.series_name}, which has the lowest.")
    if not findings:
        findings.append("暂无数据。" if zh else "No observations.")
    sections = [overview, precision, "\n".join("- " + s for s in findings), comparison]
    markdown = "\n\n".join(f"## {h}\n\n{body}" for h, body in zip(headings, sections))
    speech = " ".join([overview, *findings, comparison])
    alt = overview if len(overview) <= 150 else overview[:149] + "…"
    return Accessibility(short_alt=alt, long_description_md=markdown,
                         aria_html=_table(state, title, speech), speech_script=speech,
                         statistics=stats)
