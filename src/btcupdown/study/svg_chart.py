"""Small SVG charts for the standalone HTML report.

The page does not need a browser server.
Each chart is one figure with a caption.
"""

from __future__ import annotations


def xml(value) -> str:
    """Escape text for SVG and HTML."""
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


class SvgChart:
    """Draw one chart into a fixed view box.

    Units are pixels in the view box.
    The plot area sits inside the margins.
    """

    def __init__(self, width: int = 860, height: int = 420) -> None:
        self.w = width
        self.h = height
        self.left = 64
        self.right = 16
        self.top = 28
        self.bottom = 64
        self.parts: list[str] = []

    def finish(self, title: str, caption: str) -> str:
        """Return a figure element. The title sits above the plot."""
        body = "".join(self.parts)
        return (
            f'<figure class="chart"><svg viewBox="0 0 {self.w} {self.h}" '
            f'role="img" aria-label="{xml(title)}">'
            f'<text x="{self.left}" y="18" class="chart-title">{xml(title)}</text>'
            f"{body}</svg><figcaption>{xml(caption)}</figcaption></figure>"
        )

    def hline(self, y_value: float, y_min: float, y_max: float, label: str) -> None:
        """Draw a horizontal reference line in data units."""
        y = self._y(y_value, y_min, y_max)
        x0 = self.left
        x1 = self.w - self.right
        self.parts.append(
            f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" '
            f'class="ref-line"/>'
        )
        self.parts.append(
            f'<text x="{x1 - 4}" y="{y - 4:.1f}" text-anchor="end" class="tick">{xml(label)}</text>'
        )

    def bars(
        self,
        labels: list[str],
        values: list[float],
        lows: list[float] | None = None,
        highs: list[float] | None = None,
        colors: list[str] | None = None,
        y_max: float | None = None,
        ref: float | None = None,
        ref_label: str = "",
    ) -> None:
        """Draw vertical bars. Optional lows and highs become error bars."""
        self.bottom = 96
        if not values:
            return
        if y_max is not None:
            top = y_max
        else:
            top = max(values)
            if highs:
                top = max(top, max(highs))
            if ref is not None:
                top = max(top, ref)
            top = top * 1.15 if top else 1.0
        self._y_axis(0.0, top)
        slot = (self.w - self.left - self.right) / len(values)
        for i, value in enumerate(values):
            color = "#1f4e79" if not colors else colors[i]
            x = self.left + i * slot + slot * 0.18
            width = slot * 0.64
            y = self._y(value, 0.0, top)
            base = self._y(0.0, 0.0, top)
            self.parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" '
                f'height="{max(base - y, 0):.1f}" fill="{color}"/>'
            )
            if lows and highs:
                cx = x + width / 2
                y0 = self._y(lows[i], 0.0, top)
                y1 = self._y(highs[i], 0.0, top)
                self.parts.append(
                    f'<line x1="{cx:.1f}" y1="{y0:.1f}" x2="{cx:.1f}" y2="{y1:.1f}" '
                    f'stroke="#222" stroke-width="1.2"/>'
                )
            self._x_label(x + width / 2, labels[i])
        if ref is not None:
            self.hline(ref, 0.0, top, ref_label)

    def lines(
        self,
        labels: list[str],
        series: list[tuple[str, list[float | None], str]],
        y_min: float | None = None,
        y_max: float | None = None,
    ) -> None:
        """Draw one or more lines. None values break the stroke."""
        flat = [v for _, values, _ in series for v in values if v is not None]
        if not flat:
            return
        low = min(flat) if y_min is None else y_min
        high = max(flat) if y_max is None else y_max
        if high == low:
            high = low + 1.0
        pad = (high - low) * 0.08
        if y_min is None:
            low -= pad
        if y_max is None:
            high += pad
        self._y_axis(low, high)
        n = len(labels)
        step = (self.w - self.left - self.right) / max(n - 1, 1)
        for name, values, color in series:
            self._polyline(values, low, high, step, color)
        self._sparse_x(labels)
        self._legend(series)

    def forest(self, labels: list[str], diffs: list[float], lows: list[float], highs: list[float]) -> None:
        """Draw horizontal intervals for rate differences.

        Zero is the vertical reference.
        A point is the estimated difference.
        """
        self.left = 210
        self.right = 48
        if not diffs:
            return
        span = max(max(abs(v) for v in lows + highs + diffs), 0.01)
        x_min, x_max = -span * 1.2, span * 1.2
        n = len(labels)
        plot_h = self.h - self.top - self.bottom
        self._x_axis(x_min, x_max)
        zero = self._x(0.0, x_min, x_max)
        self.parts.append(
            f'<line x1="{zero:.1f}" y1="{self.top}" x2="{zero:.1f}" '
            f'y2="{self.h - self.bottom}" class="ref-line"/>'
        )
        for i, label in enumerate(labels):
            y = self.top + (i + 0.5) * plot_h / n
            x0 = self._x(lows[i], x_min, x_max)
            x1 = self._x(highs[i], x_min, x_max)
            xm = self._x(diffs[i], x_min, x_max)
            self.parts.append(
                f'<line x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" y2="{y:.1f}" '
                f'stroke="#1f4e79" stroke-width="2"/>'
            )
            self.parts.append(f'<circle cx="{xm:.1f}" cy="{y:.1f}" r="3.5" fill="#e07a3d"/>')
            self.parts.append(
                f'<text x="{self.left - 8}" y="{y + 4:.1f}" text-anchor="end" class="tick">'
                f"{xml(label)}</text>"
            )

    def xy_lines(
        self,
        series: list[tuple[str, list[tuple[float, float]], str]],
        x_min: float,
        x_max: float,
        y_min: float,
        y_max: float,
    ) -> None:
        """Draw lines in data coordinates. Each series is a list of x, y pairs."""
        self._y_axis(y_min, y_max)
        self._x_axis(x_min, x_max)
        for name, pairs, color in series:
            points = [
                (self._x(x_value, x_min, x_max), self._y(y_value, y_min, y_max))
                for x_value, y_value in pairs
            ]
            self._emit_points(points, color)
        self._legend([(name, [], color) for name, _, color in series])

    def scatter(self, xs: list[float], ys: list[float], color: str = "#1f4e79") -> None:
        """Draw points and a diagonal from 0 to 1."""
        self._y_axis(0.0, 1.0)
        self._x_axis(0.0, 1.0)
        x0 = self._x(0.0, 0.0, 1.0)
        y0 = self._y(0.0, 0.0, 1.0)
        x1 = self._x(1.0, 0.0, 1.0)
        y1 = self._y(1.0, 0.0, 1.0)
        self.parts.append(
            f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" class="ref-line"/>'
        )
        for x_value, y_value in zip(xs, ys):
            cx = self._x(x_value, 0.0, 1.0)
            cy = self._y(y_value, 0.0, 1.0)
            self.parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="{color}"/>')

    def _polyline(self, values, low, high, step, color: str) -> None:
        """Draw a line, breaking it at missing values."""
        current = []
        for i, value in enumerate(values):
            if value is None:
                self._emit_points(current, color)
                current = []
                continue
            x = self.left + i * step
            y = self._y(value, low, high)
            current.append((x, y))
        self._emit_points(current, color)

    def _emit_points(self, points: list[tuple[float, float]], color: str) -> None:
        """Append one polyline when at least two points exist."""
        if len(points) < 2:
            return
        body = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        self.parts.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{body}"/>'
        )

    def _y_axis(self, low: float, high: float) -> None:
        """Draw the y axis and four tick labels."""
        x = self.left
        self.parts.append(
            f'<line x1="{x}" y1="{self.top}" x2="{x}" y2="{self.h - self.bottom}" class="axis"/>'
        )
        for step in range(5):
            value = low + (high - low) * step / 4
            y = self._y(value, low, high)
            self.parts.append(
                f'<line x1="{x - 4}" y1="{y:.1f}" x2="{self.w - self.right}" y2="{y:.1f}" class="grid"/>'
            )
            self.parts.append(
                f'<text x="{x - 8}" y="{y + 4:.1f}" text-anchor="end" class="tick">{value:.3g}</text>'
            )

    def _x_axis(self, low: float, high: float) -> None:
        """Draw the x axis and four tick labels."""
        y = self.h - self.bottom
        self.parts.append(
            f'<line x1="{self.left}" y1="{y}" x2="{self.w - self.right}" y2="{y}" class="axis"/>'
        )
        for step in range(5):
            value = low + (high - low) * step / 4
            x = self._x(value, low, high)
            self.parts.append(
                f'<text x="{x:.1f}" y="{y + 16}" text-anchor="middle" class="tick">{value:.3g}</text>'
            )

    def _x_label(self, x: float, label: str) -> None:
        """Write a category label under a bar."""
        y = self.h - self.bottom + 16
        self.parts.append(
            f'<text x="{x:.1f}" y="{y}" text-anchor="end" class="tick" '
            f'transform="rotate(-35 {x:.1f} {y})">{xml(label)}</text>'
        )

    def _sparse_x(self, labels: list[str]) -> None:
        """Label about six dates along a long series."""
        if not labels:
            return
        n = len(labels)
        step = max(n // 6, 1)
        span = (self.w - self.left - self.right) / max(n - 1, 1)
        y = self.h - self.bottom + 18
        for i in range(0, n, step):
            x = self.left + i * span
            self.parts.append(
                f'<text x="{x:.1f}" y="{y}" text-anchor="middle" class="tick">{xml(labels[i])}</text>'
            )

    def _legend(self, series) -> None:
        """Write series names in the top right of the plot."""
        x = self.w - self.right - 10
        for i, (name, _, color) in enumerate(series):
            y = self.top + 14 + i * 16
            self.parts.append(
                f'<rect x="{x - 128}" y="{y - 10}" width="12" height="8" fill="{color}"/>'
            )
            self.parts.append(
                f'<text x="{x - 112}" y="{y}" class="tick">{xml(name)}</text>'
            )

    def _y(self, value: float, low: float, high: float) -> float:
        """Map a data value to a pixel y. Larger values sit higher."""
        span = high - low or 1.0
        frac = (value - low) / span
        plot_h = self.h - self.top - self.bottom
        return self.top + (1.0 - frac) * plot_h

    def _x(self, value: float, low: float, high: float) -> float:
        """Map a data value to a pixel x."""
        span = high - low or 1.0
        frac = (value - low) / span
        plot_w = self.w - self.left - self.right
        return self.left + frac * plot_w
