"""Shared image geometry, legend masking and CIE76 segmentation."""
from dataclasses import dataclass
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
    ink = (cv2.cvtColor(strip, cv2.COLOR_RGB2GRAY) < 150) & ~color
    labels, stats, _ = components(color)
    items = []
    for i, (x, y, sw, sh, area) in enumerate(stats, 1):
        if area < 15 or sw > w * 0.28 or sh > min(70, h / 2) or sh > 2 * sw:
            continue
        r = int(max(10, sh, sw * 0.26))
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
        if color[top:bottom, left:left+a].sum() > 5:
            continue
        glyphs = region[:, a:b]
        rows = np.flatnonzero(glyphs.any(axis=1))
        if len(rows) < 5 or not 0.05 < glyphs.mean() < 0.65:
            continue
        patch = strip[y:y+sh, x:x+sw]
        rgb = np.median(patch[labels[y:y+sh, x:x+sw] == i], axis=0)
        text = strip[top + rows[0]:top + rows[-1] + 1, left+a:left+b]
        items.append(LegendItem(rgb, text, (int(x), top, left+b, bottom)))
    return sorted(items, key=lambda item: (item.rect[1] // 12, item.rect[0]))


def _exclude_legend(mask: np.ndarray, image: np.ndarray, items: list[LegendItem]) -> None:
    if not items:
        return
    # Use closed, neutral-colored frames when present. A frameless legend
    # only masks the swatch and text rows, preserving neighboring samples.
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    borders = ((gray < 225) & ~mask).astype(np.uint8)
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
    """Store LAB only at colored pixels so neutral paper has minimal cost."""

    def __init__(self, rgb: np.ndarray, box: PlotBox):
        h, w = rgb.shape[:2]
        if box.right > w or box.bottom > h:
            raise ValueError("Plot box exceeds image bounds")
        self.image = rgb[box.y:box.bottom + 1, box.x:box.right + 1]
        mask = chromatic(self.image)
        self.legend = legend_items(self.image)
        _exclude_legend(mask, self.image, self.legend)
        self.rows, self.cols = np.nonzero(mask)
        self.colors = self.image[mask]
        self.lab = (lab(self.colors.reshape(-1, 1, 3)).reshape(-1, 3)
                    if len(self.colors) else np.empty((0, 3)))

    def mask(self, color_hex: str, tolerance: float) -> np.ndarray:
        target = np.frombuffer(bytes.fromhex(color_hex[1:]), np.uint8)
        delta = self.lab - lab(target.reshape(1, 1, 3))[0, 0]
        selected = np.einsum("ij,ij->i", delta, delta) <= tolerance * tolerance
        mask = np.zeros(self.image.shape[:2], np.uint8)
        mask[self.rows[selected], self.cols[selected]] = 1
        return mask

    def palette(self) -> list[np.ndarray]:
        if not len(self.colors):
            return []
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
            palette.append(rgb)
            centers.append(center)
            if len(palette) == 6:
                break
        return palette


def _is_fringe(rgb: np.ndarray, base: np.ndarray) -> bool:
    a, b = 255.0 - rgb, 255.0 - base
    factor = np.dot(a, b) / np.dot(b, b)
    return bool(factor < 1 and np.linalg.norm(a - factor * b) < 14)