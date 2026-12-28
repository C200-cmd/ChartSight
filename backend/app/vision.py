"""Shared image geometry, legend masking and CIE76 segmentation."""
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .schemas import PlotBox


def read_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.array(image.convert("RGB"))


def runs(profile: np.ndarray, gap: int = 0) -> list[tuple[int, int]]:
    """Half-open ranges of ink, joining gaps up to the specified width."""
    idx = np.flatnonzero(profile)
    if not len(idx):
        return []
    breaks = np.flatnonzero(np.diff(idx) > gap + 1)
    return list(zip([int(idx[0]), *(idx[breaks + 1].astype(int).tolist())],
                    [*(idx[breaks] + 1).astype(int).tolist(), int(idx[-1]) + 1]))


def chromatic(rgb: np.ndarray) -> np.ndarray:
    high, low = rgb.max(axis=2), rgb.min(axis=2)
    return (high - low > 36) & (high > 65) & (low < 220)


def lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)


def hex_rgb(rgb: np.ndarray) -> str:
    return "#" + bytes(rgb.astype(np.uint8)).hex().upper()


def components(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    _, labels, stats, centers = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    return labels, stats[1:], centers[1:]


@dataclass
class LegendItem:
    rgb: np.ndarray
    text: np.ndarray
    rect: tuple[int, int, int, int]


def legend_items(strip: np.ndarray) -> list[LegendItem]:
    """Locate a compact swatch followed by a row of neutral text."""
    h, w = strip.shape[:2]
    if min(h, w) < 5:
        return []
    color = chromatic(strip)
    gray = cv2.cvtColor(strip, cv2.COLOR_RGB2GRAY)
    ink = (gray < 150) & ~color
    items = _swatches(strip, color, ink)
    if items:
        return items
    # Restrict neutral swatches to flat, filled rectangles. Join dash segments
    # before looking for text so the first dash cannot be mistaken for a glyph.
    neutral = (gray < 195) & ~color
    labels, stats, _ = components(neutral)
    keep = np.zeros(len(stats) + 1, bool)
    for i, (x, y, sw, sh, area) in enumerate(stats, 1):
        keep[i] = (sw >= max(8, 2*sh) and area >= sw*sh*0.78 and sw < w*0.28
                   and x > 1 and y > 1 and x+sw < w-1 and y+sh < h-1)
    flat = keep[labels]
    return _swatches(strip, flat, ink & ~flat, mono=True)


def _swatches(strip: np.ndarray, swatches: np.ndarray, ink: np.ndarray,
              mono: bool = False) -> list[LegendItem]:
    h, w = strip.shape[:2]
    shapes = swatches
    if mono:
        kernel = np.ones((1, max(5, min(25, w//50) | 1)), np.uint8)
        shapes = cv2.morphologyEx(swatches.astype(np.uint8), cv2.MORPH_CLOSE, kernel)
    labels, stats, _ = components(shapes)
    items = []
    for i, (x, y, sw, sh, area) in enumerate(stats, 1):
        if area < 15 or sw > w * 0.28 or sh > min(70, h / 2) or sh > 2 * sw:
            continue
        r = int(max(10, sh, sw * (0.35 if mono else 0.26)))
        mid = int(y + sh // 2)
        top, bottom = max(0, mid - r), min(h, mid + r + 1)
        left = int(x + sw)
        region = ink[top:bottom, left:left + w // 2]
        words = runs(region.any(axis=0), max(6, int(r * 0.87)))
        if not words:
            continue
        a, b = words[0]
        if a > 4 * r or b - a < max(8, r) or b - a > 25 * r:
            continue
        # A closer swatch between this component and the text means
        # this is a data marker beside the legend, not part of it.
        if swatches[top:bottom, left:left+a].sum() > 5:
            continue
        glyphs = region[:, a:b]
        rows = np.flatnonzero(glyphs.any(axis=1))
        if mono and (sw < len(rows) or a < 3):
            continue
        if len(rows) < 5 or not 0.05 < glyphs.mean() < 0.65:
            continue
        patch = strip[y:y+sh, x:x+sw]
        pixels = (labels[y:y+sh, x:x+sw] == i) & swatches[y:y+sh, x:x+sw]
        rgb = np.median(patch[pixels], axis=0)
        text = strip[top + rows[0]:top + rows[-1] + 1, left+a:left+b]
        items.append(LegendItem(rgb, text, (int(x), top, left+b, bottom)))
    return sorted(items, key=lambda item: (item.rect[1] // 12, item.rect[0]))


def _exclude_legend(mask: np.ndarray, gray: np.ndarray, color: np.ndarray,
                    items: list[LegendItem]) -> None:
    if not items:
        return
    # Use closed, neutral-colored frames when present. A frameless legend
    # only masks the swatch and text rows, preserving neighboring samples.
    borders = ((gray < 225) & ~color).astype(np.uint8)
    contours, _ = cv2.findContours(borders, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    frames = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if 0.9*w*h < cv2.contourArea(contour) < mask.size * 0.35 and w > 20 and h > 12:
            frames.append((x, y, x+w, y+h))
    for item in items:
        x, y, right, bottom = item.rect
        mid = (y+bottom)//2
        for a, b, c, d in frames:
            if a < x and right < c and b < mid < d:
                mask[b:d, a:c] = False
                break
        mask[max(0, y-2):bottom+2, max(0, x-2):right+2] = False


class Foreground:
    """Separate chromatic and neutral ink, retaining only pixels outside legends."""

    def __init__(self, rgb: np.ndarray, box: PlotBox):
        h, w = rgb.shape[:2]
        if box.right > w or box.bottom > h:
            raise ValueError("Plot box exceeds image bounds")
        self.image = rgb[box.y:box.bottom + 1, box.x:box.right + 1]
        self.gray = cv2.cvtColor(self.image, cv2.COLOR_RGB2GRAY)
        mask = chromatic(self.image)
        self.legend = legend_items(self.image)
        self.valid = np.ones(mask.shape, bool)
        _exclude_legend(self.valid, self.gray, mask, self.legend)
        mask &= self.valid
        self.neutral = self.valid & ~mask & (self.gray < 200)
        self.neutral[:2] = self.neutral[-2:] = False
        self.neutral[:, :2] = self.neutral[:, -2:] = False
        pale = self.neutral & (self.gray >= 160)
        grid_rows = pale.mean(axis=1) >= 0.8
        grid_cols = pale.mean(axis=0) >= 0.8
        self.neutral[grid_rows] &= ~pale[grid_rows]
        self.neutral[:, grid_cols] &= ~pale[:, grid_cols]
        # A pale antialiased edge next to a much darker core is not a second trace.
        darkest = cv2.erode(self.gray, np.ones((3, 3), np.uint8))
        self.neutral &= self.gray - darkest <= 24
        self.rows, self.cols = np.nonzero(mask)
        self.colors = self.image[mask]
        self.lab = (lab(self.colors.reshape(-1, 1, 3)).reshape(-1, 3)
                    if len(self.colors) else np.empty((0, 3)))

    @cached_property
    def whisker_ink(self) -> np.ndarray:
        """Find narrow dark strokes even where JPEG chroma bleeds from a bar."""
        # Measure luminance contrast with the local fill or paper. Unlike
        # neutral series segmentation this preserves thin, softened stems.
        background = cv2.morphologyEx(self.gray, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        contrast = cv2.subtract(background, self.gray)
        # Require both absolute and relative contrast. Light fills otherwise
        # retain an antialias halo that can extend past the actual cap.
        ink = (self.valid & (self.gray < cv2.multiply(background, 0.6)) & (contrast >= 32)).astype(np.uint8)
        # Isolated ringing pixels have neither vertical nor horizontal support.
        stems = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 1), np.uint8))
        caps = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, 5), np.uint8))
        return (stems | caps).astype(bool)

    def mask(self, color_hex: str, tolerance: float) -> np.ndarray:
        target = np.frombuffer(bytes.fromhex(color_hex[1:]), np.uint8)
        center = lab(target.reshape(1, 1, 3))[0, 0]
        luminance = int(cv2.cvtColor(target.reshape(1, 1, 3), cv2.COLOR_RGB2GRAY)[0, 0])
        if np.ptp(target) <= 36 and luminance < 200:
            match = self.neutral & (self.gray >= luminance-tolerance) & (self.gray <= luminance+tolerance)
            if match.any():
                delta = lab(self.image[match].reshape(-1, 1, 3)).reshape(-1, 3) - center
                match[match] = np.einsum("ij,ij->i", delta, delta) <= tolerance*tolerance
            return match.astype(np.uint8)
        delta = self.lab - center
        selected = np.einsum("ij,ij->i", delta, delta) <= tolerance * tolerance
        mask = np.zeros(self.image.shape[:2], np.uint8)
        mask[self.rows[selected], self.cols[selected]] = 1
        return mask

    def palette(self) -> list[np.ndarray]:
        if not len(self.colors):
            return self._ink_palette()
        # Rank quantized bins, then recover the most frequent original RGB
        # in each. Reject faint antialiased fringes of a stronger hue.
        sample = self.colors[::max(1, len(self.colors) // 200000)]
        bins = (sample // 8).astype(np.int32) @ np.array([1024, 32, 1])
        hist = np.bincount(bins)
        palette, centers = [], []
        for k in hist.argsort()[::-1][:64]:
            if hist[k] < max(6, hist.max() * 0.006):
                break
            colors, counts = np.unique(sample[bins == k], axis=0, return_counts=True)
            rgb = colors[counts.argmax()]
            center = lab(rgb.reshape(1, 1, 3))[0, 0]
            if any(np.linalg.norm(center - c) < 22 for c in centers):
                continue
            if any(_is_fringe(rgb, c) for c in palette):
                continue
            # A rim blended with a grid or a dark stem can form a distinct
            # color bin but does not support a separate stroke or marker.
            if palette:
                _, stats, _ = components(self.mask(hex_rgb(rgb), 15))
                if not len(stats) or stats[:, 4].max() < 8:
                    continue
            palette.append(rgb)
            centers.append(center)
            if len(palette) == 6:
                break
        return palette or self._ink_palette()

    def _ink_palette(self) -> list[np.ndarray]:
        """Rank supported luminance modes, rejecting isolated labels and specks."""
        gray = self.gray[self.neutral]
        hist = np.bincount(gray, minlength=200)
        palette, levels = [], []
        for k in hist.argsort()[::-1]:
            if hist[k] < max(8, hist.max()*0.01):
                break
            if any(abs(int(k)-v) <= 36 for v in levels):
                continue
            mode = self.neutral & (self.gray == k)
            _, stats, _ = components(mode)
            h, w = mode.shape
            if not any(area >= 8 and (sw >= max(8, w*0.012) or sh >= 0.08*h)
                       for _, _, sw, sh, area in stats) and len(stats) < 4:
                continue
            if _only_whiskers(mode, stats):
                continue
            palette.append(np.median(self.image[mode], axis=0).astype(np.uint8))
            levels.append(int(k))
            if len(palette) == 6:
                break
        return palette


def _only_whiskers(mode: np.ndarray, stats: np.ndarray) -> bool:
    """A color confined to capped vertical stems is not a separate series."""
    stems = 0
    for x, y, w, h, area in stats:
        if area < 8:
            continue
        if w < 5 or h < 7 or area > 0.6*w*h:
            return False
        widths = mode[y:y+h, x:x+w].sum(axis=1)
        if min(widths[:3].max(), widths[-3:].max()) < 0.7*w or np.median(widths) > 0.45*w:
            return False
        stems += 1
    return stems > 0


def _is_fringe(rgb: np.ndarray, base: np.ndarray) -> bool:
    # Subtracting each mean cancels the unknown neutral background in
    # rgb = alpha * base + (1 - alpha) * gray.
    chroma, reference = rgb - rgb.mean(), base - base.mean()
    energy = reference @ reference
    if not energy:
        return False
    alpha = (chroma @ reference) / energy
    return bool(0 < alpha < 0.92 and np.linalg.norm(chroma - alpha*reference) < 14)
