#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sleep-pillow electronics enclosure - parametric STL generator.

Generates one printable STL containing two parts laid out on the build plate:
  * bottom shell  (walls, ports, cable exits, strap lugs, screw posts)
  * top lid       (mic grille, pot access, vents, lip, screw holes)

No external dependencies. Geometry is a CSG of axis-aligned boxes evaluated on
an exact plane grid, so the exported mesh is watertight and 2-manifold
(every edge is shared by exactly two triangles).

Usage:  python3 generate_enclosure.py [output.stl] [--part both|shell|lid]
"""

import math
import os
import struct
import sys

MM = 1000  # internal units: microns


def q(v):
    """mm -> integer microns (exact grid coordinates)."""
    return int(round(v * MM))


# --------------------------------------------------------------------------
# Parameters (mm) - tweak these and re-run to get a different box.
# --------------------------------------------------------------------------
WALL = 2.4          # side wall thickness
FLOOR = 2.4         # floor thickness
IN_L = 130.0        # inner length  (X)
IN_W = 80.0         # inner width   (Y)
IN_H = 21.6         # inner depth   (Z)

OUT_L = IN_L + 2 * WALL          # 134.8
OUT_W = IN_W + 2 * WALL          # 84.8
SH_H = FLOOR + IN_H              # 24.0  shell outer height

X0, X1 = WALL, WALL + IN_L       # 2.4 .. 132.4   inner cavity in X
Y0, Y1 = WALL, WALL + IN_W       # 2.4 .. 82.4    inner cavity in Y
ZF = FLOOR                       # 2.4            inner floor level

LID_T = 2.6         # lid plate thickness
LIP_H = 4.0         # how deep the lid lip drops into the shell
LIP_T = 1.6         # lip thickness
LIP_CLR = 0.35      # clearance per side between lip and cavity wall

POST = 10.0         # corner screw post footprint (square)
PILOT = 2.5         # pilot hole for M3 self-tapping screw
PILOT_DEPTH = 14.0
SCREW_CLR = 3.3     # lid through hole
SCREW_CB = 6.6      # lid counterbore
SCREW_CB_D = 1.4    # counterbore depth

CHAMF = 2.4         # stepped chamfer on the four vertical corners
CHAMF_STEPS = 3

POSTS = [(X0 + POST / 2, Y0 + POST / 2),
         (X1 - POST / 2, Y0 + POST / 2),
         (X0 + POST / 2, Y1 - POST / 2),
         (X1 - POST / 2, Y1 - POST / 2)]

# Openings ------------------------------------------------------------------
WIN_A = (26.0, 62.0, 3.2, 12.0)     # -Y wall: MCU USB-C / buttons   x0,x1,z0,z1
WIN_B = (72.0, 96.0, 3.2, 10.0)     # -Y wall: TF card slot
NOTCH_SPK = (35.0, 49.0, 16.0)      # -X wall: speaker cable  y0,y1,z0 (open to rim)
NOTCH_PWR = (30.0, 40.0, 16.0)      # +X wall: 5V power cable
PRY = (55.0, 67.0)                  # +X rim relief so a fingernail lifts the lid

VENT_TOP = [20.0, 32.0, 44.0, 56.0, 68.0, 80.0, 92.0]   # +Y wall
VENT_BOT = [104.0, 114.0, 124.0]                        # -Y wall (right of ports)
VENT_W, VENT_Z0, VENT_Z1 = 3.0, 6.0, 16.0

# Strap lugs (2 cm velcro) --------------------------------------------------
LUG_OUT = 9.0
LUG_T = 3.2
LUG_Y0, LUG_Y1 = 25.0, 59.0
SLOT_Y0, SLOT_Y1 = 31.0, 53.0
SLOT_W = 3.5

# Lid features --------------------------------------------------------------
GRILLE_X0, GRILLE_Y0 = 78.0, 47.0
GRILLE_COLS, GRILLE_ROWS = 7, 5
GRILLE_PITCH, GRILLE_HOLE = 6.2, 2.6
POT_HOLE = (104.0, 10.0, 115.0, 21.0)               # x0,y0,x1,y1
LID_VENTS = [30.0, 38.0, 46.0, 54.0, 62.0]
LID_VENT_Y0, LID_VENT_Y1, LID_VENT_W = 24.0, 36.0, 3.0

PLATE_GAP = 12.0    # gap between the two parts on the build plate


# --------------------------------------------------------------------------
# Tiny CSG kernel: ordered add/sub of axis-aligned boxes
# --------------------------------------------------------------------------
class Part:
    def __init__(self, name):
        self.name = name
        self.ops = []

    def add(self, x0, y0, z0, x1, y1, z1):
        self.ops.append((1, (q(x0), q(y0), q(z0), q(x1), q(y1), q(z1))))

    def sub(self, x0, y0, z0, x1, y1, z1):
        self.ops.append((0, (q(x0), q(y0), q(z0), q(x1), q(y1), q(z1))))

    def corner_chamfer(self, x0, y0, x1, y1, z0, z1, c=CHAMF, steps=CHAMF_STEPS):
        """Stepped 45-degree relief on all four vertical corners of a block."""
        s = c / steps
        for i in range(steps):
            a, b = i * s, c - i * s
            self.sub(x0, y0, z0, x0 + a + s, y0 + b, z1)          # (-X,-Y)
            self.sub(x1 - a - s, y0, z0, x1, y0 + b, z1)          # (+X,-Y)
            self.sub(x0, y1 - b, z0, x0 + a + s, y1, z1)          # (-X,+Y)
            self.sub(x1 - a - s, y1 - b, z0, x1, y1, z1)          # (+X,+Y)


def rasterize(part):
    ops = part.ops
    xs = sorted({b[0] for _, b in ops} | {b[3] for _, b in ops})
    ys = sorted({b[1] for _, b in ops} | {b[4] for _, b in ops})
    zs = sorted({b[2] for _, b in ops} | {b[5] for _, b in ops})
    xi = {v: i for i, v in enumerate(xs)}
    yi = {v: i for i, v in enumerate(ys)}
    zi = {v: i for i, v in enumerate(zs)}
    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
    grid = bytearray(nx * ny * nz)

    for kind, (x0, y0, z0, x1, y1, z1) in ops:
        i0, i1 = xi[x0], xi[x1]
        j0, j1 = yi[y0], yi[y1]
        k0, k1 = zi[z0], zi[z1]
        if i0 >= i1 or j0 >= j1 or k0 >= k1:
            continue
        run = (b'\x01' if kind else b'\x00') * (i1 - i0)
        for k in range(k0, k1):
            for j in range(j0, j1):
                base = (k * ny + j) * nx
                grid[base + i0:base + i1] = run
    return xs, ys, zs, grid, nx, ny, nz


def surface(part):
    """Boundary quads of the voxel solid, as (v0,v1,v2,v3) in CCW order."""
    xs, ys, zs, g, nx, ny, nz = rasterize(part)
    quads = []
    ap = quads.append
    for k in range(nz):
        z0, z1 = zs[k] / MM, zs[k + 1] / MM
        for j in range(ny):
            y0, y1 = ys[j] / MM, ys[j + 1] / MM
            base = (k * ny + j) * nx
            for i in range(nx):
                if not g[base + i]:
                    continue
                x0, x1 = xs[i] / MM, xs[i + 1] / MM
                if i == 0 or not g[base + i - 1]:
                    ap(((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)))
                if i == nx - 1 or not g[base + i + 1]:
                    ap(((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)))
                if j == 0 or not g[base + i - nx]:
                    ap(((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)))
                if j == ny - 1 or not g[base + i + nx]:
                    ap(((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)))
                if k == 0 or not g[base + i - nx * ny]:
                    ap(((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)))
                if k == nz - 1 or not g[base + i + nx * ny]:
                    ap(((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)))
    return quads


def to_triangles(quads, flip_x180=False, offset=(0.0, 0.0, 0.0)):
    """Optionally rotate 180 deg about X (proper rotation: winding is kept)."""
    ox, oy, oz = offset
    tris = []
    for quad in quads:
        v = [(x + ox, -y + oy, -z + oz) if flip_x180 else (x + ox, y + oy, z + oz)
             for (x, y, z) in quad]
        tris.append((v[0], v[1], v[2]))
        tris.append((v[0], v[2], v[3]))
    return tris


def check_manifold(tris):
    """Every directed edge must appear exactly once (=> watertight, oriented)."""
    edges = {}
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            if e in edges:
                return False, "duplicate directed edge %r" % (e,)
            edges[e] = 1
    for (a, b) in edges:
        if (b, a) not in edges:
            return False, "open edge %r" % ((a, b),)
    return True, "%d directed edges paired" % len(edges)


def normal(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx_, ny_, nz_ = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    n = math.sqrt(nx_ * nx_ + ny_ * ny_ + nz_ * nz_) or 1.0
    return nx_ / n, ny_ / n, nz_ / n


def write_stl(path, tris, title="sleep-pillow enclosure"):
    with open(path, "wb") as f:
        f.write(title.encode("ascii", "ignore")[:80].ljust(80, b"\0"))
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            f.write(struct.pack("<3f", *normal(a, b, c)))
            f.write(struct.pack("<3f", *a))
            f.write(struct.pack("<3f", *b))
            f.write(struct.pack("<3f", *c))
            f.write(b"\0\0")


# --------------------------------------------------------------------------
# Part A: bottom shell
# --------------------------------------------------------------------------
def build_shell():
    p = Part("shell")
    p.add(0, 0, 0, OUT_L, OUT_W, SH_H)                       # solid body
    p.corner_chamfer(0, 0, OUT_L, OUT_W, 0, SH_H)            # soften vertical corners
    p.sub(X0, Y0, ZF, X1, Y1, SH_H)                          # hollow it out

    # corner screw posts + pilot holes
    for cx, cy in POSTS:
        p.add(cx - POST / 2, cy - POST / 2, ZF, cx + POST / 2, cy + POST / 2, SH_H)
    for cx, cy in POSTS:
        p.sub(cx - PILOT / 2, cy - PILOT / 2, SH_H - PILOT_DEPTH,
              cx + PILOT / 2, cy + PILOT / 2, SH_H)

    # -Y wall: connector windows (MCU USB-C, TF card)
    for x0, x1, z0, z1 in (WIN_A, WIN_B):
        p.sub(x0, 0, z0, x1, Y0, z1)

    # cable exits: open to the rim so wiring drops in during assembly
    y0, y1, z0 = NOTCH_SPK
    p.sub(0, y0, z0, X0, y1, SH_H)
    y0, y1, z0 = NOTCH_PWR
    p.sub(X1, y0, z0, OUT_L, y1, SH_H)

    # fingernail relief on the +X rim (lid pops off without tools)
    p.sub(X1, PRY[0], SH_H - 1.2, OUT_L, PRY[1], SH_H)

    # ventilation
    for x in VENT_TOP:
        p.sub(x, Y1, VENT_Z0, x + VENT_W, OUT_W, VENT_Z1)
    for x in VENT_BOT:
        p.sub(x, 0, VENT_Z0, x + VENT_W, Y0, VENT_Z1)

    # low zone ribs: keep boards from sliding into each other, with wire gaps
    p.add(70.0, 42.0, ZF, 100.0, 44.0, ZF + 4.0)
    p.add(110.0, 42.0, ZF, X1, 44.0, ZF + 4.0)
    p.add(22.0, Y0, ZF, 24.0, 40.0, ZF + 4.0)
    p.add(22.0, 52.0, ZF, 24.0, Y1, ZF + 4.0)

    # strain-relief arches next to both cable exits
    for x0, x1, ya, yb in ((5.0, 9.0, 33.0, 51.0), (125.8, 129.8, 26.0, 46.0)):
        p.add(x0, ya, ZF, x1, ya + 4.0, ZF + 8.0)
        p.add(x0, yb - 4.0, ZF, x1, yb, ZF + 8.0)
        p.add(x0, ya, ZF + 8.0, x1, yb, ZF + 10.4)

    # velcro strap lugs on both short ends
    p.add(-LUG_OUT, LUG_Y0, 0, 0, LUG_Y1, LUG_T)
    p.sub(-LUG_OUT + 2.5, SLOT_Y0, 0, -LUG_OUT + 2.5 + SLOT_W, SLOT_Y1, LUG_T)
    p.corner_chamfer(-LUG_OUT, LUG_Y0, 0, LUG_Y1, 0, LUG_T, c=1.6, steps=2)
    p.add(OUT_L, LUG_Y0, 0, OUT_L + LUG_OUT, LUG_Y1, LUG_T)
    p.sub(OUT_L + LUG_OUT - 2.5 - SLOT_W, SLOT_Y0, 0,
          OUT_L + LUG_OUT - 2.5, SLOT_Y1, LUG_T)
    p.corner_chamfer(OUT_L, LUG_Y0, OUT_L + LUG_OUT, LUG_Y1, 0, LUG_T, c=1.6, steps=2)
    return p


# --------------------------------------------------------------------------
# Part B: lid  (modelled in assembly orientation: z=0 is the inner face)
# --------------------------------------------------------------------------
def build_lid():
    p = Part("lid")
    p.add(0, 0, 0, OUT_L, OUT_W, LID_T)
    p.corner_chamfer(0, 0, OUT_L, OUT_W, -LIP_H, LID_T)

    lo_x0, lo_x1 = X0 + LIP_CLR, X1 - LIP_CLR
    lo_y0, lo_y1 = Y0 + LIP_CLR, Y1 - LIP_CLR
    keep = POST + 3.6                      # stay clear of the corner posts
    # long sides
    p.add(X0 + keep, lo_y0, -LIP_H, X1 - keep, lo_y0 + LIP_T, 0)
    p.add(X0 + keep, lo_y1 - LIP_T, -LIP_H, X1 - keep, lo_y1, 0)
    # -X side, split around the speaker cable notch
    p.add(lo_x0, Y0 + keep, -LIP_H, lo_x0 + LIP_T, NOTCH_SPK[0] - 2.0, 0)
    p.add(lo_x0, NOTCH_SPK[1] + 2.0, -LIP_H, lo_x0 + LIP_T, Y1 - keep, 0)
    # (+X side is intentionally left open so the lid can be lifted there)

    for cx, cy in POSTS:
        p.sub(cx - SCREW_CLR / 2, cy - SCREW_CLR / 2, 0,
              cx + SCREW_CLR / 2, cy + SCREW_CLR / 2, LID_T)
        p.sub(cx - SCREW_CB / 2, cy - SCREW_CB / 2, LID_T - SCREW_CB_D,
              cx + SCREW_CB / 2, cy + SCREW_CB / 2, LID_T)

    for c in range(GRILLE_COLS):
        for r in range(GRILLE_ROWS):
            hx = GRILLE_X0 + c * GRILLE_PITCH
            hy = GRILLE_Y0 + r * GRILLE_PITCH
            p.sub(hx, hy, 0, hx + GRILLE_HOLE, hy + GRILLE_HOLE, LID_T)

    p.sub(POT_HOLE[0], POT_HOLE[1], 0, POT_HOLE[2], POT_HOLE[3], LID_T)

    for x in LID_VENTS:
        p.sub(x, LID_VENT_Y0, 0, x + LID_VENT_W, LID_VENT_Y1, LID_T)
    return p


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    part = "both"
    for a in sys.argv[1:]:
        if a.startswith("--part"):
            part = a.split("=", 1)[1] if "=" in a else "both"
    out = args[0] if args else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "sleep_pillow_enclosure.stl")

    tris = []
    if part in ("both", "shell"):
        tris += to_triangles(surface(build_shell()))
    if part in ("both", "lid"):
        # rotate 180 deg about X so the lip points up -> prints flat, no support
        lid_y = (OUT_W + PLATE_GAP + OUT_W) if part == "both" else OUT_W
        tris += to_triangles(surface(build_lid()), flip_x180=True,
                             offset=(0.0, lid_y, LID_T))

    ok, msg = check_manifold(tris)
    print("manifold: %s (%s)" % (ok, msg))
    if not ok:
        sys.exit("mesh is not watertight - aborting")

    write_stl(out, tris)
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    print("triangles : %d" % len(tris))
    print("bbox      : X %.1f..%.1f  Y %.1f..%.1f  Z %.1f..%.1f mm"
          % (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))
    print("plate     : %.1f x %.1f mm" % (max(xs) - min(xs), max(ys) - min(ys)))
    print("written   : %s (%.2f MB)" % (out, os.path.getsize(out) / 1e6))


if __name__ == "__main__":
    main()
