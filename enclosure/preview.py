#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render SVG previews of the enclosure (no dependencies).

Isometric + top views with flat shading and painter's algorithm.
Usage: python3 preview.py
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from generate_enclosure import (build_shell, build_lid, surface, to_triangles,
                                normal, OUT_L, OUT_W, SH_H, LID_T, LIP_H)


def norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def render(tris_by_color, eye, w, h, scale=None, pad=16, light=(0.4, -0.75, 0.55)):
    eye = norm(eye)
    up = (0, 0, 1) if abs(dot(eye, (0, 0, 1))) < 0.98 else (0, 1, 0)
    sx = norm(cross(up, eye))
    sy = cross(eye, sx)
    light = norm(light)

    faces = []
    for base_rgb, tris in tris_by_color:
        for a, b, c in tris:
            n = normal(a, b, c)
            if dot(n, eye) <= 0.02:
                continue
            depth = (dot(a, eye) + dot(b, eye) + dot(c, eye)) / 3.0
            sh = 0.32 + 0.68 * max(0.0, dot(n, light)) ** 0.85
            col = "#%02x%02x%02x" % tuple(
                max(0, min(255, int(ch * sh))) for ch in base_rgb)
            pts = [(dot(p, sx), dot(p, sy)) for p in (a, b, c)]
            faces.append((depth, col, pts))
    faces.sort(key=lambda f: f[0])

    xs = [p[0] for _, _, pts in faces for p in pts]
    ys = [p[1] for _, _, pts in faces for p in pts]
    if scale is None:
        scale = min((w - 2 * pad) / (max(xs) - min(xs)),
                    (h - 2 * pad) / (max(ys) - min(ys)))
    ox = pad - min(xs) * scale + ((w - 2 * pad) - (max(xs) - min(xs)) * scale) / 2
    oy = h - pad + min(ys) * scale - ((h - 2 * pad) - (max(ys) - min(ys)) * scale) / 2

    out = []
    for _, col, pts in faces:
        d = " ".join("%.2f,%.2f" % (p[0] * scale + ox, oy - p[1] * scale)
                     for p in pts)
        out.append('<polygon points="%s" fill="%s"/>' % (d, col))
    return "\n".join(out), scale, ox, oy


SHELL_RGB = (108, 158, 214)
LID_RGB = (226, 178, 108)

shell_t = to_triangles(surface(build_shell()))
lid_asm = to_triangles(surface(build_lid()), offset=(0.0, 0.0, SH_H))
lid_print = to_triangles(surface(build_lid()), flip_x180=True,
                         offset=(0.0, OUT_W * 2 + 12.0, LID_T))

panels = []
W, H = 900, 520

body, _, _, _ = render([(SHELL_RGB, shell_t)], (-0.62, -0.78, 0.52), W, H)
panels.append(("1 / 底壳（装元件的一半）", body, ""))

body2, _, _, _ = render([(LID_RGB, lid_asm)], (-0.55, -0.72, 0.62), W, H)
panels.append(("2 / 上盖（内侧朝下，麦克风格栅在右上）", body2, ""))

body3, _, _, _ = render([(SHELL_RGB, shell_t), (LID_RGB, lid_asm)],
                        (-0.62, -0.78, 0.48), W, H)
panels.append(("3 / 合盖后", body3, ""))

# --- top view of the shell with zone labels -------------------------------
top, sc, ox, oy = render([(SHELL_RGB, shell_t)], (0, 0, 1), W, H, pad=58)
def P(x, y):
    return (x * sc + ox, oy - y * sc)
labels = [
    (46, 22, "主控 ESP32-C3 / XIAO", "USB-C 朝下方开窗"),
    (86, 18, "MP3-TF-16P", "TF 卡朝下方开窗"),
    (117, 24, "PAM8403 功放", "电位器对准盖上方孔"),
    (100, 62, "ASR-PRO 语音板", "麦克风朝上，对准盖上格栅"),
    (13, 60, "走线区", "喇叭线出口 + 过线桥"),
]
ann = []
for x, y, t1, t2 in labels:
    px, py = P(x, y)
    ann.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="600" '
               'text-anchor="middle" fill="#12314f">%s</text>' % (px, py, t1))
    ann.append('<text x="%.1f" y="%.1f" font-size="11" text-anchor="middle" '
               'fill="#37536e">%s</text>' % (px, py + 15, t2))
panels.append(("4 / 底壳俯视 + 元件分区建议", top, "\n".join(ann)))

svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
       'viewBox="0 0 %d %d">' % (W, H * len(panels), W, H * len(panels)),
       '<rect width="100%" height="100%" fill="#f7f9fb"/>']
for i, (title, body, ann) in enumerate(panels):
    svg.append('<g transform="translate(0,%d)">' % (i * H))
    svg.append('<rect x="0" y="0" width="%d" height="%d" fill="#f7f9fb" '
               'stroke="#dde4ea"/>' % (W, H))
    svg.append('<text x="20" y="30" font-size="16" font-weight="700" '
               'fill="#12314f" font-family="sans-serif">%s</text>' % title)
    svg.append('<g font-family="sans-serif">%s\n%s</g>' % (body, ann))
    svg.append('</g>')
svg.append('</svg>')

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "preview.svg")
open(path, "w", encoding="utf-8").write("\n".join(svg))
print("wrote", path, "%.2f MB" % (os.path.getsize(path) / 1e6))
