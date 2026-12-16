#!/usr/bin/env python3
"""Genera luces_d.svg / luces_m.svg (guirnalda C9 del tema navideño).

Uso: python3 scripts/luces_navidad.py
Escribe en public/assets/. El sitio las inlinea desde site_html._nav_luces_markup().
"""
from __future__ import annotations

import math
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "public" / "assets"

COLS = {
    "y": ("#F6C945", "#FFE9A0"),
    "g": ("#3E9A50", "#A9DDB0"),
    "r": ("#D93A2B", "#F7A79C"),
    "o": ("#EE8A1B", "#FBC98A"),
}
SEQ = "ygro"


def bez(p0, p1, p2, t):
    u = 1 - t
    return (
        u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
        u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
    )


def bezd(p0, p1, p2, t):
    u = 1 - t
    return (
        2 * u * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0]),
        2 * u * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1]),
    )


def path(p0, p1, p2):
    return f"M{p0[0]:.1f} {p0[1]:.1f} Q{p1[0]:.1f} {p1[1]:.1f} {p2[0]:.1f} {p2[1]:.1f}"


def bulb(x, y, ang, c, s):
    col, _hi = COLS[c]
    return (
        f'<g transform="translate({x:.1f} {y:.1f}) rotate({ang:.1f}) scale({s})" class="b b-{c}">'
        f'<path d="M-2.6 5.2 C-5.2 8.2 -5.6 13.2 -3.4 17 C-2.2 19.2 -1.1 20.8 0 22.6 '
        f'C1.1 20.8 2.2 19.2 3.4 17 C5.6 13.2 5.2 8.2 2.6 5.2 Z" fill="{col}" '
        f'stroke="#10141C" stroke-width=".9" stroke-linejoin="round"/>'
        f'<path d="M-2.9 4.2 L2.9 4.2 L2.6 6 L-2.6 6 Z" fill="#14161B"/>'
        f'<rect x="-2.3" y="0" width="4.6" height="4.6" rx="1" fill="#14161B"/>'
        f'<path d="M-2.6 8.4 C-3.1 10.4 -3 12.6 -2.3 14.2" fill="none" stroke="#fff" '
        f'stroke-opacity=".85" stroke-width="1.1" stroke-linecap="round"/>'
        f"</g>"
    )


def garland(segs, n_each, s, cable="#3B5278", skip=None, cw=1.3):
    out = [f'<g fill="none" stroke="{cable}" stroke-width="{cw}" stroke-linecap="round">']
    for sg in segs:
        out.append(f'<path d="{path(*sg)}"/>')
    out.append("</g>")
    k = 0
    for (p0, p1, p2), n in zip(segs, n_each):
        for i in range(n):
            t = (i + 0.5) / n
            x, y = bez(p0, p1, p2, t)
            dx, dy = bezd(p0, p1, p2, t)
            ang = -math.degrees(math.atan2(dy, dx))
            if ang > 90:
                ang -= 180
            if ang < -90:
                ang += 180
            if not (skip and skip[0] < x < skip[1]):
                out.append(bulb(x, y, 0, SEQ[k % 4], s))
            k += 1
    return "\n".join(out)


D = [((720, 2), (380, 84), (0, 20)), ((720, 2), (1060, 84), (1440, 20))]
M = [((195, 1), (100, 96), (0, 16)), ((195, 1), (262, 70), (330, 20))]


def svg(cls, vb, body):
    return (
        f'<svg class="nav-luces {cls} nav-only" viewBox="{vb}" '
        f'preserveAspectRatio="xMidYMin meet" aria-hidden="true" focusable="false">\n'
        f"{body}\n</svg>\n"
    )


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "luces_d.svg").write_text(
        svg("nav-luces-d", "0 0 1440 150", garland(D, [7, 7], 1.85, cw=1.6)),
        encoding="utf-8",
    )
    (ASSETS / "luces_m.svg").write_text(
        svg("nav-luces-m", "0 0 390 120", garland(M, [4, 2], 1.45, cw=1.5)),
        encoding="utf-8",
    )
    print(f"Escritos {ASSETS / 'luces_d.svg'} y {ASSETS / 'luces_m.svg'}")


if __name__ == "__main__":
    main()
