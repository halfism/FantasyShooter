# -*- coding: utf-8 -*-
"""FantasyShooter 角色建模 v2：截面放样 + 弧面甲片 + 布料褶皱。

与 v1（倒角箱拼装）的差别：躯干/四肢/袍子用**一串椭圆截面放样**成曲面，
甲片用**带厚度的弧形壳**贴着身体长，布料用**半径调制**做出褶皱。
面数从 700~1500 提到 2500~5000，光滑面与硬面混用。

约定（与 UE 侧 FSUtil::AddModel 对齐）
  - 局部坐标：+X 朝前，+Y 朝右，+Z 朝上；脚底 z=0，整体高度归一到 100。
  - 每个角色拆 6 个"材质层"，各自一个 OBJ / 一个组件：
        body 主色 / trim 点缀 / dark 暗部 / steel 中性金属 / skin 皮肤 / glow 自发光
  - 某一层没有面就不导出，UE 侧也不会建那个组件。

跑法：
  blender.exe -b --factory-startup --python Tools/blender/gen_characters.py
产物：
  ArtSource/Models/<name>_<role>.obj
  Saved/blender_chars/<name>.png（彩色三视图）
"""
import bpy
import bmesh
import math
import os
from mathutils import Vector, Euler

ROOT = r"G:/Epic/UnrealProjects/FantasyShooter58"
OUT = os.path.join(ROOT, "ArtSource", "Models")
PREV = os.path.join(ROOT, "Saved", "blender_chars")
ROLES = ("body", "trim", "dark", "steel", "skin", "glow")
TAU = 6.283185307179586

# 与 C++ 侧配色口径一一对应（敌兵由 FFSEnemyDef 的 Color/Accent 驱动，这里只是预览用）
PAL = {
    "knight":   dict(body=(0.22, 0.68, 0.98), trim=(1.00, 0.80, 0.25),
                     dark=(0.09, 0.24, 0.48), steel=(0.42, 0.47, 0.55),
                     skin=(0.93, 0.87, 0.78), glow=(0.66, 0.95, 1.00)),
    "slime":    dict(body=(0.42, 0.86, 0.52), trim=(0.95, 1.00, 0.92),
                     dark=(0.20, 0.46, 0.30), steel=(0.55, 0.58, 0.64),
                     skin=(0.95, 0.98, 0.90), glow=(0.70, 1.00, 0.80)),
    "runner":   dict(body=(0.86, 0.74, 0.46), trim=(1.00, 0.93, 0.68),
                     dark=(0.44, 0.36, 0.22), steel=(0.55, 0.58, 0.64),
                     skin=(0.90, 0.84, 0.72), glow=(1.00, 0.88, 0.55)),
    "grunt":    dict(body=(0.92, 0.34, 0.32), trim=(1.00, 0.76, 0.36),
                     dark=(0.38, 0.14, 0.14), steel=(0.62, 0.64, 0.70),
                     skin=(0.80, 0.52, 0.40), glow=(1.00, 0.82, 0.45)),
    "brute":    dict(body=(0.62, 0.40, 0.94), trim=(0.96, 0.88, 1.00),
                     dark=(0.30, 0.18, 0.48), steel=(0.55, 0.58, 0.64),
                     skin=(0.86, 0.78, 0.92), glow=(0.90, 0.80, 1.00)),
    "mage":     dict(body=(0.30, 0.80, 0.92), trim=(0.96, 0.96, 1.00),
                     dark=(0.12, 0.36, 0.46), steel=(0.62, 0.64, 0.70),
                     skin=(0.92, 0.86, 0.78), glow=(0.80, 1.00, 1.00)),
    "archmage": dict(body=(0.88, 0.22, 0.56), trim=(1.00, 0.90, 0.45),
                     dark=(0.40, 0.08, 0.26), steel=(0.62, 0.64, 0.70),
                     skin=(0.92, 0.86, 0.78), glow=(1.00, 0.82, 0.60)),
    "shielder": dict(body=(0.54, 0.62, 0.74), trim=(0.96, 0.80, 0.32),
                     dark=(0.20, 0.24, 0.30), steel=(0.72, 0.76, 0.84),
                     skin=(0.90, 0.84, 0.76), glow=(0.96, 0.84, 0.42)),
    "splitter": dict(body=(0.64, 0.46, 0.96), trim=(0.72, 1.00, 0.80),
                     dark=(0.32, 0.20, 0.52), steel=(0.55, 0.58, 0.64),
                     skin=(0.90, 0.86, 0.96), glow=(0.76, 1.00, 0.86)),
    "warlord":  dict(body=(0.38, 0.33, 0.31), trim=(1.00, 0.42, 0.12),
                     dark=(0.16, 0.14, 0.14), steel=(0.44, 0.42, 0.42),
                     skin=(0.60, 0.50, 0.44), glow=(1.00, 0.55, 0.15)),
    "tyrant":   dict(body=(0.32, 0.17, 0.36), trim=(1.00, 0.55, 0.25),
                     dark=(0.14, 0.08, 0.18), steel=(0.42, 0.36, 0.40),
                     skin=(0.70, 0.58, 0.52), glow=(1.00, 0.62, 0.28)),
}

os.makedirs(OUT, exist_ok=True)
os.makedirs(PREV, exist_ok=True)


# ---------------------------------------------------------------- 基础工具
def _xform(verts, loc, rot, size=None, taper=None, shift=None):
    m = Euler((math.radians(rot[0]), math.radians(rot[1]), math.radians(rot[2])), 'XYZ').to_matrix()
    for v in verts:
        c = v.co.copy()
        if size:
            c.x *= size[0]
            c.y *= size[1]
            c.z *= size[2]
        if taper and c.z > 0:
            c.x *= taper[0]
            c.y *= taper[1]
        if shift and c.z > 0:
            c.x += shift[0]
            c.y += shift[1]
        v.co = m @ c + Vector(loc)


def _bevel(bm, verts, offset, segments=1, smooth=False):
    if offset <= 0:
        return
    edges = set()
    for v in verts:
        for e in v.link_edges:
            edges.add(e)
    try:
        res = bmesh.ops.bevel(bm, geom=list(edges), offset=offset, offset_type='OFFSET',
                              segments=segments, profile=0.5, affect='EDGES',
                              clamp_overlap=True)
        if smooth:
            for f in res.get("faces", []):
                f.smooth = True
    except Exception as ex:
        print("BEVEL skip:", ex)


class Kit:
    """一个角色的六个材质层。"""

    def __init__(self, name):
        self.name = name
        self.bm = {r: bmesh.new() for r in ROLES}
        self._last = []

    # ---------- 放样：一串截面 -> 曲面 ----------
    def loft(self, role, sections, seg=18, smooth=True, cap=True, close=True,
             a0=0.0, a1=TAU):
        """sections: [(z, rx, ry, cx, cy, fold)]，fold=(幅度, 频率) 做布料褶皱。"""
        bm = self.bm[role]
        made = []
        closed = close and abs((a1 - a0) - TAU) < 1e-6
        n = seg if closed else seg + 1
        rings = []
        for s in sections:
            z, rx, ry = s[0], s[1], s[2]
            cx = s[3] if len(s) > 3 else 0.0
            cy = s[4] if len(s) > 4 else 0.0
            fold = s[5] if len(s) > 5 else None
            ring = []
            for i in range(n):
                t = a0 + (a1 - a0) * (i / seg)
                f = 1.0
                if fold:
                    ph = fold[2] if len(fold) > 2 else 0.0
                    f += fold[0] * math.cos(fold[1] * t + ph)
                v = bm.verts.new((cx + math.cos(t) * rx * f,
                                  cy + math.sin(t) * ry * f, z))
                ring.append(v)
                made.append(v)
            rings.append(ring)
        for i in range(len(rings) - 1):
            a, b = rings[i], rings[i + 1]
            for j in range(n - (0 if closed else 1)):
                k = (j + 1) % n
                bm.faces.new((a[j], a[k], b[k], b[j])).smooth = smooth
        if cap:
            bm.faces.new(list(reversed(rings[0]))).smooth = False
            bm.faces.new(rings[-1]).smooth = False
        self._last = made
        return bm

    # ---------- 半椭圆盖：肩甲 / 头盔 / 驼峰 ----------
    def dome(self, role, loc, rx, ry, h, seg=16, rings=5, smooth=True, tilt=(0, 0, 0)):
        secs = []
        for i in range(rings + 1):
            a = (math.pi * 0.5) * i / rings
            secs.append((math.sin(a) * h, max(0.12, math.cos(a)) * rx,
                         max(0.12, math.cos(a)) * ry))
        self.loft(role, secs, seg=seg, smooth=smooth)
        _xform(self._last, loc, tilt)
        return self.bm[role]

    # ---------- 带厚度的弧形甲片：裙甲 / 护腕 / 胸甲 ----------
    def arc(self, role, z0, z1, r0, r1, a0, a1, thick=1.6, seg=10,
            cx=0.0, cy=0.0, smooth=False, bulge=0.0, ry_mul=1.0):
        # ry_mul：躯干截面是椭圆（rx != ry），弧片也要按同一比例压扁，
        # 否则甲片两侧会从身体里翘出来，看着像围了一圈飘带。
        bm = self.bm[role]
        rows = []
        for (z, r) in ((z0, r0), (z1, r1)):
            outer, inner = [], []
            for i in range(seg + 1):
                t = a0 + (a1 - a0) * i / seg
                b = 1.0 + bulge * math.sin(math.pi * i / seg)
                outer.append(bm.verts.new((cx + math.cos(t) * (r + thick) * b,
                                           cy + math.sin(t) * (r + thick) * b * ry_mul, z)))
                inner.append(bm.verts.new((cx + math.cos(t) * r * b,
                                           cy + math.sin(t) * r * b * ry_mul, z)))
            rows.append((outer, inner))
        (bo, bi), (to, ti) = rows
        for i in range(seg):
            bm.faces.new((bo[i], bo[i + 1], to[i + 1], to[i])).smooth = smooth
            bm.faces.new((bi[i + 1], bi[i], ti[i], ti[i + 1])).smooth = smooth
            bm.faces.new((ti[i], ti[i + 1], to[i + 1], to[i])).smooth = False
            bm.faces.new((bo[i], bo[i + 1], bi[i + 1], bi[i])).smooth = False
        bm.faces.new((bo[0], to[0], ti[0], bi[0])).smooth = False
        bm.faces.new((bo[seg], bi[seg], ti[seg], to[seg])).smooth = False
        return bm

    # ---------- 倒角箱 ----------
    def box(self, role, loc, size, rot=(0, 0, 0), bevel=1.2, seg=2, taper=(1, 1),
            shift=(0, 0), smooth=False):
        bm = self.bm[role]
        verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        _xform(verts, loc, rot, size, taper, shift)
        _bevel(bm, verts, bevel, seg, smooth)
        return bm

    # ---------- 两点之间的锥台（肢体，可带肌肉鼓包） ----------
    def tube(self, role, p0, p1, r0, r1, seg=12, smooth=True, mid=None):
        bm = self.bm[role]
        a, b = Vector(p0), Vector(p1)
        d = b - a
        if d.length < 1e-4:
            return bm
        L = d.length
        d.normalize()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.95 else Vector((0, 1, 0))
        u = d.cross(up).normalized()
        v = d.cross(u).normalized()
        stops = [0.0, 1.0] if not mid else [0.0, mid[0], 1.0]
        radii = [r0, r1] if not mid else [r0, r1 * mid[1], r1]
        rings = []
        for i, t in enumerate(stops):
            c = a + d * (L * t)
            rr = radii[i]
            ring = []
            for k in range(seg):
                ang = TAU * k / seg
                ring.append(bm.verts.new(c + (u * math.cos(ang) + v * math.sin(ang)) * rr))
            rings.append(ring)
        for i in range(len(rings) - 1):
            for k in range(seg):
                m = (k + 1) % seg
                bm.faces.new((rings[i][k], rings[i][m], rings[i + 1][m], rings[i + 1][k])).smooth = smooth
        bm.faces.new(list(reversed(rings[0]))).smooth = False
        bm.faces.new(rings[-1]).smooth = False
        return bm

    # ---------- 锥 / 尖刺 ----------
    def cone(self, role, base, tip, r, seg=10, smooth=True):
        bm = self.bm[role]
        a, t = Vector(base), Vector(tip)
        d = (t - a).normalized()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.95 else Vector((0, 1, 0))
        u = d.cross(up).normalized()
        v = d.cross(u).normalized()
        ring = []
        for i in range(seg):
            ang = TAU * i / seg
            ring.append(bm.verts.new(a + (u * math.cos(ang) + v * math.sin(ang)) * r))
        apex = bm.verts.new(t)
        for i in range(seg):
            j = (i + 1) % seg
            bm.faces.new((ring[i], ring[j], apex)).smooth = smooth
        bm.faces.new(list(reversed(ring))).smooth = False
        return bm

    # ---------- 球（三轴压扁） ----------
    def sph(self, role, loc, r, squash=(1, 1, 1), seg=16, rings=10, smooth=True):
        bm = self.bm[role]
        try:
            res = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0)
        except TypeError:
            res = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, diameter=1.0)
        vs = res["verts"]
        for v in vs:
            v.co = Vector((v.co.x * r * squash[0] + loc[0],
                           v.co.y * r * squash[1] + loc[1],
                           v.co.z * r * squash[2] + loc[2]))
        sset = set(vs)
        for f in bm.faces:
            if all(v in sset for v in f.verts):
                f.smooth = smooth
        return bm

    # ---------- 薄片（刀身 / 盾面） ----------
    def slab(self, role, loc, size, rot=(0, 0, 0), taper=(1, 1), shift=(0, 0), bevel=0.8):
        return self.box(role, loc, size, rot=rot, bevel=bevel, seg=1, taper=taper, shift=shift)


# ---------------------------------------------------------------- 通用零件
# 比例基准（整体高 100）：脚 0 / 膝 28 / 胯 46 / 腰 54 / 肩 80 / 颈 84 / 头 85~99
# 半宽：头 7 / 胸 13~15 / 胯 12 / 大腿 6 / 肩甲外沿 19
# **手臂必须挂在 y=±15 之外**，否则会被躯干剪影整个吞掉（v2 第一版就是这么废的）。
def shoulder_cap(K, y, z, r, role="body", rim="trim"):
    """肩甲：半球盖 + 底沿一圈薄边 + 一颗铆钉。"""
    K.dome(role, (0, y, z), r, r * 0.96, r * 0.90, seg=14, rings=4)
    K.loft(rim, [(z - 0.8, r * 1.04, r * 0.99), (z + 0.6, r * 1.02, r * 0.97)],
           seg=14, smooth=False)
    K.sph("steel", (0, y, z + r * 0.80), r * 0.16, seg=8, rings=5)


def limb(K, pts, radii, role, seg=10, mid=1.08):
    """折线肢体：pts 是关节坐标，radii 逐段半径。"""
    for i in range(len(pts) - 1):
        K.tube(role, pts[i], pts[i + 1], radii[i], radii[i + 1], seg=seg,
               mid=(0.55, mid))


def eyes(K, x, y, z, r=1.6, dy=4.0):
    for s in (-1, 1):
        K.sph("glow", (x, s * dy, z), r, squash=(0.7, 1.0, 1.1), seg=10, rings=6)


def belt(K, z, rx, ry, role="trim", h=3.0):
    K.loft(role, [(z, rx, ry), (z + h, rx * 1.03, ry * 1.03)], seg=18, smooth=False)


# ---------------------------------------------------------------- 角色
def build_knight(K):
    """玩家：蓝甲枪骑士。重点：胸甲/肩甲/面甲三层甲片 + 褶皱披风。"""
    for s in (-1, 1):
        K.box("dark", (2.5, s * 8.5, 5), (18, 12.5, 10), bevel=2.2, seg=2)
        K.box("dark", (11.0, s * 8.5, 3.6), (10, 10.5, 6.0), bevel=1.8, seg=2)
        K.tube("body", (0, s * 8.5, 9), (1, s * 8.5, 27), 6.0, 4.8, mid=(0.6, 1.1))
        K.dome("steel", (1, s * 8.5, 26), 5.2, 4.8, 4.0, seg=12, rings=3)
        K.tube("dark", (0, s * 8.5, 28), (0, s * 8.2, 44), 7.2, 6.0, mid=(0.45, 1.06))
    # 战裙（下摆轻微褶皱）
    K.loft("body", [(42, 11.0, 9.0), (48, 12.6, 10.2, 0, 0, (0.02, 9)),
                    (54, 13.4, 10.8, 0, 0, (0.04, 9))], seg=20, smooth=True)
    # 躯干：腰 10.2 → 胸 13.6 → 肩 13.8
    K.loft("body", [(50, 10.2, 8.2), (58, 11.2, 8.8), (68, 12.8, 9.6),
                    (77, 13.6, 10.0), (80, 10.4, 8.2)], seg=20, smooth=True)
    # 胸甲：只包前 110°，薄（厚 0.9），色走 steel —— 蓝色躯干上才看得出"这是一块甲"
    K.arc("steel", 60, 78.5, 13.3, 13.8, -0.95, 0.95, thick=0.9, seg=10, bulge=0.03, ry_mul=0.75)
    K.arc("trim", 76.5, 78.8, 13.4, 13.9, -0.95, 0.95, thick=0.9, seg=10, ry_mul=0.75)
    K.box("glow", (13.0, 0, 68), (1.6, 5.0, 7.0), bevel=0.6, seg=1)
    belt(K, 54, 13.4, 11.0)
    K.box("steel", (13.2, 0, 56.5), (2.0, 4.4, 4.0), bevel=0.7, seg=1)
    # 肩 + 手臂：手臂挂在 y=±14.6，外沿 19 —— 一定在躯干剪影之外
    for s in (-1, 1):
        shoulder_cap(K, s * 12.8, 78.5, 6.2)
        limb(K, [(0, s * 14.6, 76), (3, s * 15.4, 60), (8, s * 14.8, 46)],
             [4.4, 3.8, 3.2], "dark")
        K.box("steel", (10, s * 14.8, 44), (5.5, 5.5, 6.5), bevel=1.5, seg=2)
    # 颈 / 头 / 盔
    K.loft("dark", [(79, 4.8, 5.0), (85, 4.4, 4.6)], seg=12, smooth=True)
    K.loft("body", [(84, 6.2, 6.6), (89, 7.8, 8.2), (95, 7.4, 7.8), (100, 4.8, 5.2)],
           seg=18, smooth=True)
    K.arc("body", 86, 98, 7.4, 7.5, -0.62, 0.62, thick=1.0, seg=8, cx=1.0, bulge=0.02, ry_mul=1.02)
    K.box("glow", (8.2, 0, 92), (1.4, 8.8, 2.0), bevel=0.5, seg=1)
    for s in (-1, 1):     # 颊甲
        a0, a1 = (0.85, 1.55) if s > 0 else (1.60, 2.30)
        K.arc("body", 86, 96, 7.3, 7.3, a0, a1, thick=1.0, seg=5, cx=1.0)
    K.box("trim", (-0.5, 0, 103), (12.0, 2.2, 9.0), bevel=0.8, seg=1, taper=(0.32, 0.7))
    for s in (-1, 1):
        K.sph("steel", (1.5, s * 5.8, 97.0), 1.1, seg=8, rings=5)
    # 披风：越往下越宽，褶皱越深
    K.loft("dark", [(82, 1.6, 10.5, -6.8, 0, (0.02, 7)),
                    (68, 1.9, 13.5, -10.0, 0, (0.06, 7)),
                    (54, 2.1, 15.5, -12.6, 0, (0.09, 7)),
                    (40, 2.1, 17.0, -14.2, 0, (0.12, 7))], seg=16, smooth=True)
    K.arc("trim", 79, 82, 11.6, 12.2, math.pi * 1.02, math.pi * 1.98, thick=1.8, seg=8)
    # 短枪
    K.box("steel", (22, 13, 47), (19, 5.6, 6.2), bevel=1.2, seg=2)
    K.tube("steel", (31, 13, 47.5), (42, 13, 47.5), 2.3, 1.9, seg=10)
    K.box("dark", (17.5, 13, 42), (5.4, 4.8, 8.0), bevel=1.4, seg=2)
    K.box("dark", (14, 13, 45), (7, 5, 7), bevel=1.6, seg=2)
    K.box("glow", (21, 13, 50.6), (9, 1.8, 1.0), bevel=0.4, seg=1)
    K.box("steel", (26, 13, 51.4), (4, 3.2, 2.0), bevel=0.6, seg=1)


def build_slime(K):
    """凝胶：主穹顶 + 三块垂坠 + 两只大眼 + 一张裂口。"""
    K.loft("body", [(6, 26, 26), (12, 30, 30), (26, 34, 34), (40, 31, 31),
                    (50, 22, 22), (56, 10, 10)], seg=22, smooth=True)
    K.loft("dark", [(0, 27, 27), (5, 29.5, 29.5)], seg=22, smooth=False)
    for (x, y, r, h) in ((-16, 10, 9, 12), (14, -12, 7.5, 10), (2, 20, 6.5, 8)):
        K.loft("body", [(h + 10, r * 0.6, r * 0.6, x, y), (h, r, r, x, y),
                        (1, r * 0.5, r * 0.5, x, y)], seg=12, smooth=True)
    for s in (-1, 1):
        K.sph("dark", (27, s * 12, 40), 7.2, squash=(0.55, 1.0, 1.0), seg=12, rings=7)
        K.sph("glow", (30, s * 12, 40), 5.4, squash=(0.5, 1.0, 1.0), seg=12, rings=7)
    K.arc("dark", 14, 26, 30, 31.5, -0.55, 0.55, thick=2.2, seg=10, bulge=0.12)
    K.sph("glow", (31, 0, 20), 2.2, squash=(0.6, 1.6, 0.8), seg=8, rings=5)


def build_runner(K):
    """尖啸者：长腿、前倾的流线躯干、长爪与背脊。"""
    for s in (-1, 1):
        K.tube("dark", (0, s * 7.5, 2), (2, s * 8, 26), 3.2, 4.6, mid=(0.35, 1.25))
        K.tube("dark", (2, s * 8, 26), (-2, s * 8, 44), 3.4, 4.4, mid=(0.4, 1.2))
        K.box("dark", (3, s * 8, 2), (12, 6, 4), bevel=1.2, seg=2)
    K.loft("body", [(34, 12, 9, 0, 0), (40, 15, 11, 3, 0), (46, 16, 11.5, 6, 0),
                    (52, 12, 9, 8, 0), (56, 6, 5, 6, 0)], seg=18, smooth=True)
    K.loft("body", [(52, 6.5, 6.0, 12, 0), (58, 7.6, 6.6, 15, 0),
                    (62, 4.0, 3.4, 17, 0)], seg=16, smooth=True)
    K.box("glow", (21, 0, 55), (2.4, 3.2, 9.5), bevel=0.5, seg=1, rot=(0, -14, 0))
    for s in (-1, 1):
        K.cone("trim", (16, s * 5.5, 58), (24, s * 4.0, 62), 1.8)
        K.cone("body", (2, s * 6, 50), (-6, s * 9, 74), 3.0)
        K.cone("body", (-2, s * 5, 44), (-11, s * 7.5, 62), 2.4)
        K.tube("trim", (12, s * 10, 42), (24, s * 15, 24), 2.6, 1.4)
        K.cone("trim", (24, s * 15, 24), (33, s * 17, 12), 1.5)
        K.tube("dark", (10, s * 9, 44), (20, s * 11, 36), 3.0, 2.2)


def build_grunt(K):
    """刀兵：桶状躯干 + 皮革护肩 + 獠牙 + 缺口大刀。"""
    for s in (-1, 1):
        K.box("dark", (2, s * 9.5, 5), (18, 13, 10), bevel=2.2, seg=2)
        K.box("dark", (10.5, s * 9.5, 3.6), (10, 11, 6.0), bevel=1.8, seg=2)
        K.tube("body", (0, s * 9.5, 9), (0, s * 9, 32), 6.6, 5.6, mid=(0.55, 1.1))
        K.arc("trim", 30, 33.5, 5.8, 6.2, -0.9, 0.9, thick=1.0, seg=8, cy=s * 9)
    K.loft("body", [(36, 13.5, 10.5), (46, 15.0, 11.5), (58, 16.4, 12.4),
                    (68, 16.0, 12.0), (70, 11.2, 8.8)], seg=20, smooth=True)
    K.arc("dark", 38, 52, 15.2, 16.0, -1.1, 1.1, thick=1.2, seg=10, bulge=0.05, ry_mul=0.76)
    belt(K, 52, 16.2, 12.4)
    for s in (-1, 1):
        shoulder_cap(K, s * 14.6, 70, 6.6, role="dark", rim="trim")
        limb(K, [(0, s * 16.2, 68), (4, s * 17.0, 52), (9, s * 16.2, 38)],
             [5.0, 4.3, 3.6], "dark")
        K.box("skin", (11, s * 16.2, 35), (6.2, 6.2, 6.2), bevel=1.8, seg=2)
    # 头：颅骨 + 下颌 + 獠牙
    K.loft("skin", [(73, 5.6, 5.8), (79, 7.4, 7.4), (86, 7.2, 7.0), (91, 4.0, 4.2)],
           seg=16, smooth=True)
    K.box("skin", (7.0, 0, 76), (5.0, 10.0, 6.0), bevel=1.6, seg=2, taper=(0.8, 0.9))
    for s in (-1, 1):
        K.cone("trim", (8.2, s * 4.0, 75), (11.2, s * 4.4, 83), 1.5)
        K.sph("glow", (8.2, s * 3.2, 81), 1.6, squash=(0.6, 1.0, 1.1), seg=10, rings=6)
    K.box("steel", (-1.5, 0, 88), (12, 14, 4.0), bevel=1.4, seg=2, taper=(0.85, 0.85))
    # 大刀
    K.tube("dark", (12, 17, 38), (20, 19, 50), 2.2, 2.0, seg=8)
    K.box("steel", (29, 19, 28), (4.2, 7.5, 24), bevel=1.2, seg=2, rot=(0, -28, 0),
          taper=(1.4, 0.55))
    K.box("trim", (19, 19, 41), (6.5, 8.5, 3.4), bevel=1.0, seg=2, rot=(0, -20, 0))


def build_brute(K):
    """巨兽：驼背肉山，两条触地长臂，肩背骨刺。"""
    for s in (-1, 1):
        K.tube("body", (-2, s * 15, 3), (-3, s * 17, 24), 9.5, 8.0, mid=(0.5, 1.1))
        K.tube("dark", (0, s * 21, 56), (2, s * 27, 26), 9.0, 7.6, mid=(0.45, 1.1))
        K.sph("body", (6, s * 28, 18), 11.0, squash=(1.0, 0.95, 0.9), seg=14, rings=8)
        K.cone("trim", (10, s * 31, 12), (16, s * 34, 8), 2.4)
    K.loft("body", [(16, 20, 17), (26, 25, 21), (40, 28, 23), (52, 27, 22),
                    (64, 22, 18), (72, 14, 12)], seg=20, smooth=True)
    K.dome("body", (-8, 0, 60), 22, 19, 16, seg=18, rings=5, tilt=(0, -10, 0))
    K.loft("dark", [(60, 10, 10, 16, 0), (67, 12.5, 11.5, 20, 0), (72, 10, 9.4, 23, 0),
                    (75, 5.0, 4.6, 24, 0)], seg=16, smooth=True)
    K.box("dark", (25, 0, 64), (7.5, 17, 8), bevel=2.0, seg=2, taper=(0.8, 0.85))
    for s in (-1, 1):
        K.cone("trim", (26, s * 6, 60), (33, s * 8, 64), 2.6)
        K.sph("glow", (29, s * 5.0, 69), 2.2, squash=(0.7, 1.0, 1.0), seg=10, rings=6)
        K.cone("dark", (-2, s * 12, 68), (-8, s * 20, 90), 4.0)
    K.cone("dark", (-8, 0, 74), (-16, 0, 96), 4.4)
    K.cone("dark", (-14, 0, 66), (-24, 0, 84), 3.4)


def build_mage(K):
    """术士：带褶皱的长袍 + 兜帽 + 法杖（杖头浮一颗晶）。"""
    K.loft("body", [(10, 20.5, 18.5, 0, 0, (0.06, 8)), (22, 20.0, 18.0, 0, 0, (0.05, 8)),
                    (34, 18.5, 16.5, 0, 0, (0.03, 8)), (48, 15.5, 14.0), (60, 13.0, 12.0),
                    (70, 10.5, 10.0), (76, 8.0, 7.8)], seg=22, smooth=True)
    # 下摆加厚一圈（用放样环，不是空心圆筒）
    K.loft("dark", [(8, 21.0, 19.0), (20, 20.6, 18.6)], seg=22, smooth=False)
    belt(K, 46, 16.2, 14.8, role="trim", h=2.4)
    K.loft("body", [(74, 10.0, 10.0), (82, 11.6, 11.2), (90, 9.2, 8.8),
                    (98, 4.6, 4.8)], seg=18, smooth=True)
    K.arc("dark", 78, 90, 10.2, 11.2, -0.50, 0.50, thick=0.8, seg=8, bulge=0.02, ry_mul=0.98)
    for s in (-1, 1):
        K.sph("glow", (10.9, s * 2.6, 85), 1.5, squash=(0.6, 1.0, 1.1), seg=10, rings=6)
    for s in (-1, 1):
        K.tube("body", (5, s * 9, 70), (11, s * 13, 56), 4.6, 5.2, mid=(0.5, 1.15))
        K.tube("dark", (11, s * 13, 55), (13, s * 12, 46), 4.0, 3.2)
        K.sph("skin", (14, s * 12, 44), 2.8, seg=10, rings=6)
    K.tube("dark", (12, 18, 8), (17, 20, 78), 2.0, 1.7, seg=10)
    K.sph("glow", (17, 20, 82), 5.2, seg=14, rings=9)
    K.arc("trim", 76, 82, 3.2, 3.8, 0, TAU, thick=1.4, seg=8, cx=17, cy=20)


def build_archmage(K):
    """巫师领主：更高的袍、肩部尖角、三尖冠、肩外法球。"""
    K.loft("body", [(8, 24.5, 21.5, 0, 0, (0.06, 9)), (24, 23.5, 20.5, 0, 0, (0.05, 9)),
                    (42, 21.0, 18.5, 0, 0, (0.03, 9)), (58, 17.0, 15.5), (72, 14.0, 13.0),
                    (82, 10.5, 9.8)], seg=24, smooth=True)
    K.loft("dark", [(6, 25.2, 22.2), (18, 24.4, 21.4)], seg=24, smooth=False)
    belt(K, 56, 18.2, 16.4, role="trim", h=2.8)
    K.loft("body", [(80, 12.5, 12.0), (90, 14.0, 13.4), (98, 10.5, 10.0),
                    (106, 5.0, 5.0)], seg=20, smooth=True)
    K.arc("dark", 86, 98, 12.4, 13.6, -0.50, 0.50, thick=0.8, seg=8, bulge=0.02, ry_mul=0.98)
    for s in (-1, 1):
        K.sph("glow", (13.2, s * 3.0, 93), 1.6, squash=(0.6, 1.0, 1.1), seg=10, rings=6)
    for s in (-1, 1):
        K.cone("trim", (2, s * 10, 96), (-8, s * 24, 116), 4.2)
        K.tube("body", (7, s * 11, 84), (15, s * 17, 64), 5.2, 6.0, mid=(0.5, 1.15))
        K.tube("dark", (15, s * 17, 62), (17, s * 15, 52), 4.6, 3.4)
        K.sph("skin", (18, s * 15, 50), 3.0, seg=10, rings=6)
    K.tube("dark", (16, 25, 10), (20, 27, 92), 2.2, 1.8, seg=10)
    K.sph("glow", (20, 27, 96), 6.8, seg=16, rings=10)
    K.arc("trim", 88, 96, 4.2, 5.0, 0, TAU, thick=1.8, seg=10, cx=20, cy=27)
    K.sph("glow", (8, -29, 84), 6.0, seg=14, rings=9)


def build_splitter(K):
    """裂魂：两个交叠的团块，中间一道竖向发光裂缝。"""
    K.loft("body", [(8, 20, 20), (18, 27, 27), (32, 30, 30), (44, 25, 25),
                    (52, 14, 14), (56, 6, 6)], seg=20, smooth=True)
    K.dome("dark", (-16, 6, 30), 17, 17, 16, seg=16, rings=5)
    K.dome("dark", (-6, -16, 22), 12, 12, 11, seg=14, rings=4)
    K.box("glow", (20, 0, 32), (3.0, 5.0, 34), bevel=0.8, seg=1, taper=(1.3, 0.55))
    K.box("glow", (14, 0, 12), (2.2, 3.6, 10), bevel=0.6, seg=1)
    for s in (-1, 1):
        K.sph("glow", (27, s * 9, 42), 5.2, squash=(0.6, 1.0, 1.1), seg=12, rings=7)
        K.cone("trim", (-8, s * 14, 50), (-16, s * 22, 68), 3.2)


def build_shielder(K):
    """铁卫：三层胸甲 + 大肩甲 + 盔冠，左手塔盾（盾是独立甲片）。"""
    for s in (-1, 1):
        K.box("dark", (2, s * 10, 5), (20, 14, 10), bevel=2.4, seg=2)
        K.box("dark", (11.0, s * 10, 3.8), (10, 12, 6.4), bevel=1.8, seg=2)
        K.tube("body", (0, s * 10, 9), (0, s * 9.5, 34), 7.2, 6.2, mid=(0.5, 1.1))
        K.arc("trim", 31, 35, 6.6, 7.2, -0.85, 0.85, thick=1.2, seg=8, cy=s * 9.5)
    K.loft("body", [(38, 14.0, 11.0), (48, 15.6, 12.2), (58, 16.6, 13.0),
                    (68, 15.4, 12.2), (70, 11.0, 9.0)], seg=20, smooth=True)
    # 三层甲片：下腹 / 胸口 / 护颈
    K.arc("steel", 42, 52, 15.4, 16.2, -1.15, 1.15, thick=1.2, seg=10, bulge=0.04, ry_mul=0.78)
    K.arc("steel", 54, 66, 16.2, 16.8, -1.1, 1.1, thick=1.2, seg=10, bulge=0.04, ry_mul=0.78)
    K.arc("trim", 66, 69, 15.0, 15.8, -1.1, 1.1, thick=1.0, seg=10, ry_mul=0.78)
    belt(K, 40, 15.2, 11.8, role="dark", h=3.6)
    for s in (-1, 1):
        shoulder_cap(K, s * 14.2, 72, 7.4)
        limb(K, [(0, s * 16.4, 70), (4, s * 17.2, 54), (10, s * 16.4, 42)],
             [5.4, 4.6, 3.8], "dark")
        K.box("steel", (12, s * 16.4, 40), (6.4, 6.4, 7.0), bevel=1.6, seg=2)
    # 颈围 + 头盔
    K.loft("dark", [(68, 6.2, 6.6), (74, 5.8, 6.2)], seg=12, smooth=True)
    K.loft("body", [(72, 8.0, 8.4), (80, 9.6, 10.0), (88, 8.2, 8.6), (92, 4.6, 5.0)],
           seg=18, smooth=True)
    K.arc("body", 74, 89, 8.8, 9.2, -0.6, 0.6, thick=1.0, seg=8, cx=0.5, bulge=0.02, ry_mul=1.05)
    K.box("glow", (9.0, 0, 82), (1.4, 10.4, 2.2), bevel=0.5, seg=1)
    K.box("trim", (0, 0, 95), (5.6, 2.8, 7.0), bevel=0.9, seg=1, taper=(0.4, 0.9))
    # 左臂持盾
    K.box("body", (12, 21, 46), (7, 7, 12), bevel=1.6, seg=2)


def build_warlord(K):
    """熔铁君王：方铁身躯 + 巨大肩甲 + 胸甲熔缝 + 巨锤。"""
    for s in (-1, 1):
        K.loft("dark", [(0, 11, 9.5, 0, s * 14), (8, 12.5, 10.5, -1, s * 14),
                        (22, 13.5, 11.0, -2, s * 15), (32, 13, 10.5, -2, s * 15)],
               seg=14, smooth=False)
        K.box("dark", (6, s * 14, 3.0), (16, 15, 6.0), bevel=2.0, seg=2)
    K.loft("body", [(36, 21, 18), (46, 22.5, 19.5), (58, 23.5, 20.5), (70, 23, 20),
                    (78, 19, 17)], seg=20, smooth=True)
    # 肩甲：大盖 + 一圈熔边（不是竖直弧墙）
    for s in (-1, 1):
        shoulder_cap(K, s * 17.5, 76, 9.6, role="dark", rim="trim")
    # 胸甲 + 熔缝
    K.arc("steel", 44, 74, 23.0, 24.0, -0.85, 0.85, thick=1.6, seg=12, bulge=0.04, ry_mul=0.87)
    K.box("glow", (23.6, 0, 58), (1.6, 20, 2.6), bevel=0.5, seg=1)
    for i in (-1, 0, 1):
        K.box("glow", (24.0, i * 6.0, 50), (1.4, 2.6, 8.0), bevel=0.5, seg=1)
    belt(K, 40, 22.8, 20.8, role="steel", h=3.6)
    # 头 + 盔
    K.loft("dark", [(74, 5.5, 5.8), (80, 5.4, 5.7)], seg=12, smooth=True)
    K.loft("dark", [(80, 8.6, 9.2), (86, 10.0, 10.4), (92, 8.8, 9.2), (95, 4.8, 5.2)],
           seg=16, smooth=True)
    K.box("glow", (10.6, 0, 86), (1.8, 12.4, 2.6), bevel=0.5, seg=1)
    K.box("dark", (-1.5, 0, 99), (8.0, 8.0, 10.0), bevel=1.4, seg=2, taper=(0.25, 0.35))
    # 巨锤
    K.tube("dark", (-4, 24, 26), (-12, 30, 58), 4.6, 4.0, seg=10)
    K.box("steel", (-12, 32, 20), (30, 24, 24), bevel=3.2, seg=2)
    K.box("trim", (-12, 32, 22), (21, 29, 6), bevel=1.2, seg=2)


def build_tyrant(K):
    """终焉君王：下半个君王的铁裙，上半个领主的袍与三尖冠。"""
    for s in (-1, 1):
        K.box("dark", (0, s * 13, 7), (23, 17, 14), bevel=2.6, seg=2)
    K.loft("steel", [(22, 22, 20), (30, 24, 22), (36, 23, 21)], seg=20, smooth=False)
    belt(K, 38, 22.4, 20.4, role="trim", h=3.2)
    K.loft("body", [(40, 17, 16, 0, 0, (0.04, 8)), (52, 16.5, 15.5, 0, 0, (0.05, 8)),
                    (66, 15.2, 14.2), (78, 13.4, 12.4), (86, 10.0, 9.6)],
           seg=20, smooth=True)
    for s in (-1, 1):
        shoulder_cap(K, s * 13.5, 82, 7.0, role="dark", rim="trim")
        K.cone("trim", (0, s * 9, 88), (-4, s * 20, 108), 3.6)
        K.tube("body", (7, s * 12.0, 78), (13, s * 15.5, 58), 5.4, 4.6, mid=(0.5, 1.12))
        K.tube("dark", (13, s * 15.5, 56), (15, s * 13.5, 46), 4.6, 3.4)
        K.sph("skin", (16, s * 13.5, 44), 3.0, seg=10, rings=6)
    K.loft("dark", [(84, 8.2, 8.6), (92, 9.2, 9.8), (98, 7.8, 8.4), (101, 4.2, 4.6)],
           seg=16, smooth=True)
    K.box("glow", (9.2, 0, 92), (1.6, 10.4, 2.6), bevel=0.5, seg=1)
    for (yy, h, r) in ((-6.5, 11, 3.0), (0, 17, 3.8), (6.5, 11, 3.0)):
        K.cone("trim", (0, yy, 98), (-2, yy * 1.4, 98 + h), r)
    K.arc("trim", 96, 99, 8.2, 9.2, 0, TAU, thick=1.6, seg=10)
    K.box("glow", (15.0, 0, 62), (1.6, 4.4, 16), bevel=0.5, seg=1)


def build_shield(K):
    """塔盾：竖长盾面 + 中脊 + 发光徽记。"""
    K.loft("body", [(4, 15, 3.6), (28, 16, 3.4), (56, 15, 3.2), (78, 12, 3.0),
                    (90, 6, 2.6)], seg=16, smooth=False)
    K.arc("steel", 10, 84, 3.2, 3.8, -1.1, 1.1, thick=1.0, seg=8)
    K.box("glow", (3.4, 0, 46), (1.6, 5.6, 24), bevel=0.7, seg=1)
    K.box("glow", (3.4, 0, 76), (1.6, 14.0, 3.2), bevel=0.5, seg=1)
    K.sph("trim", (2.8, 0, 46), 4.0, squash=(0.5, 1.0, 1.0), seg=12, rings=7)


SHEET = [
    ("knight", build_knight),
    ("slime", build_slime),
    ("runner", build_runner),
    ("grunt", build_grunt),
    ("brute", build_brute),
    ("mage", build_mage),
    ("archmage", build_archmage),
    ("shielder", build_shielder),
    ("splitter", build_splitter),
    ("warlord", build_warlord),
    ("tyrant", build_tyrant),
    ("shield_tower", build_shield),
]


# ---------------------------------------------------------------- 导出 / 预览
def role_bbox(kit):
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for bm in kit.bm.values():
        for v in bm.verts:
            for i in range(3):
                lo[i] = min(lo[i], v.co[i])
                hi[i] = max(hi[i], v.co[i])
    return lo, hi


def normalize(kit):
    lo, hi = role_bbox(kit)
    h = hi.z - lo.z
    if h < 1e-3:
        return
    s = 100.0 / h
    for bm in kit.bm.values():
        for v in bm.verts:
            v.co = Vector(((v.co.x - lo.x) * s, (v.co.y - lo.y) * s, (v.co.z - lo.z) * s))
    lo2, hi2 = role_bbox(kit)
    cx, cy = (lo2.x + hi2.x) * 0.5, (lo2.y + hi2.y) * 0.5
    for bm in kit.bm.values():
        for v in bm.verts:
            v.co.x -= cx
            v.co.y -= cy


def role_material(name, role):
    key = "M_%s_%s" % (name, role)
    m = bpy.data.materials.get(key)
    if m:
        return m
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    c = PAL.get(name, {}).get(role, (0.6, 0.6, 0.62))
    b.inputs["Base Color"].default_value = (c[0], c[1], c[2], 1.0)
    b.inputs["Roughness"].default_value = 0.62 if role != "glow" else 0.30
    if role == "glow":
        b.inputs["Emission Color"].default_value = (c[0], c[1], c[2], 1.0)
        b.inputs["Emission Strength"].default_value = 1.1
    if role == "steel":
        b.inputs["Metallic"].default_value = 0.55
    return m


def export_role(kit, role):
    bm = kit.bm[role]
    if len(bm.faces) == 0:
        return None
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for lp in f.loops:
            lp[uv].uv = ((lp.vert.co.x + 60.0) / 120.0, (lp.vert.co.y + 60.0) / 120.0)
    me = bpy.data.meshes.new("%s_%s" % (kit.name, role))
    bm.to_mesh(me)
    me.validate()
    obj = bpy.data.objects.new("%s_%s" % (kit.name, role), me)
    bpy.context.collection.objects.link(obj)
    me.materials.append(role_material(kit.name, role))
    path = os.path.join(OUT, "%s_%s.obj" % (kit.name, role)).replace("\\", "/")
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True,
                          forward_axis='Y', up_axis='Z',
                          export_uv=True, export_normals=True,
                          export_materials=False, export_triangulated_mesh=False,
                          apply_modifiers=True)
    tris = sum(len(p.vertices) - 2 for p in me.polygons)
    bm.free()
    return tris


def setup_scene():
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    sc.render.resolution_x = 1000
    sc.render.resolution_y = 420
    sc.render.film_transparent = False
    if sc.world is None:
        sc.world = bpy.data.worlds.new("W")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0.024, 0.028, 0.04, 1)

    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = 'ORTHO'
    cam_data.ortho_scale = 360
    cam = bpy.data.objects.new("cam", cam_data)
    bpy.context.collection.objects.link(cam)
    target = Vector((0, 0, 50))
    cam.location = (0, -330, 205)
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.camera = cam

    key = bpy.data.lights.new("key", type='AREA')
    key.energy = 120000
    key.size = 180
    ko = bpy.data.objects.new("key", key)
    bpy.context.collection.objects.link(ko)
    ko.location = (150, -130, 230)
    ko.rotation_euler = (Vector((0, 0, 45)) - ko.location).to_track_quat('-Z', 'Y').to_euler()

    fill = bpy.data.lights.new("fill", type='AREA')
    fill.energy = 40000
    fill.size = 220
    fo = bpy.data.objects.new("fill", fill)
    bpy.context.collection.objects.link(fo)
    fo.location = (-170, -90, 130)
    fo.rotation_euler = (Vector((0, 0, 45)) - fo.location).to_track_quat('-Z', 'Y').to_euler()

    rim = bpy.data.lights.new("rim", type='AREA')
    rim.energy = 70000
    rim.size = 120
    ro = bpy.data.objects.new("rim", rim)
    bpy.context.collection.objects.link(ro)
    ro.location = (-60, 200, 170)
    ro.rotation_euler = (Vector((0, 0, 55)) - ro.location).to_track_quat('-Z', 'Y').to_euler()
    return sc


def render_preview(name):
    sc = setup_scene()
    objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    for i, yaw in enumerate((-90, -45, 0)):
        for o in objs:
            dup = o.copy()
            dup.data = o.data
            bpy.context.collection.objects.link(dup)
            dup.location.x += (i - 1) * 108
            dup.rotation_euler = (0, 0, math.radians(yaw))
    for o in objs:
        o.hide_render = True
    sc.render.filepath = os.path.join(PREV, "%s.png" % name).replace("\\", "/")
    bpy.ops.render.render(write_still=True)
    for o in list(bpy.context.scene.objects):
        if o.type in ('MESH', 'CAMERA', 'LIGHT'):
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.scene.camera = None


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for f in os.listdir(OUT):
        if f.lower().endswith(".obj"):
            os.remove(os.path.join(OUT, f))

    report = []
    for name, builder in SHEET:
        kit = Kit(name)
        builder(kit)
        for role in ROLES:
            if len(kit.bm[role].faces):
                bmesh.ops.recalc_face_normals(kit.bm[role], faces=kit.bm[role].faces)
        normalize(kit)
        parts = []
        total = 0
        for role in ROLES:
            t = export_role(kit, role)
            if t:
                parts.append("%s=%dt" % (role, t))
                total += t
        report.append("%-13s %5dt  %s" % (name, total, " ".join(parts)))
        print("CHAR %-13s %5dt  %s" % (name, total, " ".join(parts)))
        for role in ROLES:
            if kit.bm[role].is_valid:
                kit.bm[role].free()
        render_preview(name)

    with open(os.path.join(ROOT, "Saved", "char_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(report))
    print("CHAR DONE %d models" % len(report))


main()
