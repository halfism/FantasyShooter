# -*- coding: utf-8 -*-
"""FantasyShooter 角色建模：用 Blender bmesh 程序化生成玩家与全部兵种。

约定（与 UE 侧 FSUtil::AddModel 对齐）
  - 局部坐标：+X 朝前（角色面向），+Y 朝右，+Z 朝上；脚底 z=0，整体高度归一到 100。
  - 每个角色拆成 4 个"角色层"，各自一个 OBJ、各自一个材质槽：
        body  主色（敌兵 D.Color / 玩家蓝甲）
        trim  点缀色（D.Accent / 玩家金饰）
        dark  暗部（布料、铁件、皮革）
        glow  自发光（眼睛、徽记、熔缝）
    某一层没有面就不导出，UE 侧也就不用建那个组件。
  - 全部倒角箱 + 棱柱 + 球，硬面 low-poly，靠剪影和三大色块在小尺寸下被认出。

跑法：
  blender.exe -b --factory-startup --python Tools/blender/gen_characters.py
产物：
  ArtSource/Models/<name>_<role>.obj
  Saved/blender_chars/<name>.png（正面 / 四分之三 / 侧面三连预览）
"""
import bpy
import bmesh
import math
import os
from mathutils import Vector, Matrix, Euler

ROOT = r"G:/Epic/UnrealProjects/FantasyShooter58"
OUT = os.path.join(ROOT, "ArtSource", "Models")
PREV = os.path.join(ROOT, "Saved", "blender_chars")
ROLES = ("body", "trim", "dark", "glow")

os.makedirs(OUT, exist_ok=True)
os.makedirs(PREV, exist_ok=True)


# ---------------------------------------------------------------- 几何工具
def _xform(verts, loc, rot, size=None, taper=None, shift=None):
    """先缩放，再沿自身 Z 做锥化/错切，再旋转，最后平移。"""
    m = Euler((math.radians(rot[0]), math.radians(rot[1]), math.radians(rot[2])), 'XYZ').to_matrix()
    for v in verts:
        c = v.co.copy()
        if size:
            # create_cube 的顶点在 ±0.5，所以这里乘 size 就是"满尺寸"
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


def _bevel(bm, verts, offset):
    if offset <= 0:
        return
    edges = set()
    for v in verts:
        for e in v.link_edges:
            edges.add(e)
    try:
        bmesh.ops.bevel(bm, geom=list(edges), offset=offset, offset_type='OFFSET',
                        segments=1, profile=0.5, affect='EDGES', clamp_overlap=True)
    except Exception as ex:
        print("BEVEL skip:", ex)


class Kit:
    """一个角色四个材质层的 bmesh 集合。"""

    def __init__(self, name):
        self.name = name
        self.bm = {r: bmesh.new() for r in ROLES}

    # -- 倒角箱：低模的主力形状 --------------------------------------
    def box(self, role, loc, size, rot=(0, 0, 0), bevel=1.2, taper=(1, 1),
            shift=(0, 0), smooth=False):
        bm = self.bm[role]
        verts = bmesh.ops.create_cube(bm, size=1.0)["verts"]
        _xform(verts, loc, rot, size, taper, shift)
        _bevel(bm, verts, bevel)
        return bm

    # -- 棱柱 / 锥台 ---------------------------------------------------
    def cyl(self, role, loc, r0, r1, h, seg=10, rot=(0, 0, 0),
            taper=None, smooth=False):
        bm = self.bm[role]
        z0, z1 = loc[2] - h * 0.5, loc[2] + h * 0.5
        base = Vector(loc)
        m = Euler((math.radians(rot[0]), math.radians(rot[1]), math.radians(rot[2])), 'XYZ').to_matrix()

        def ring(z, r):
            out = []
            for i in range(seg):
                a = 2 * math.pi * i / seg
                p = Vector((math.cos(a) * r, math.sin(a) * r, z - loc[2]))
                out.append(bm.verts.new(m @ p + base))
            return out

        lo, hi = ring(z0, r0), ring(z1, r1)
        for i in range(seg):
            j = (i + 1) % seg
            f = bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
            f.smooth = smooth
        bm.faces.new(list(reversed(lo))).smooth = smooth
        bm.faces.new(hi).smooth = smooth
        return bm

    # -- 球（可三轴压扁） -------------------------------------------------
    def sph(self, role, loc, r, squash=(1, 1, 1), seg=12, rings=8, smooth=True,
            rot=(0, 0, 0)):
        bm = self.bm[role]
        try:
            res = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0)
        except TypeError:
            res = bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, diameter=1.0)
        verts = res["verts"]
        m = Euler((math.radians(rot[0]), math.radians(rot[1]), math.radians(rot[2])), 'XYZ').to_matrix()
        for v in verts:
            c = Vector((v.co.x * r * squash[0], v.co.y * r * squash[1], v.co.z * r * squash[2]))
            v.co = m @ c + Vector(loc)
        for f in bm.faces:
            if all(v in verts for v in f.verts):
                f.smooth = smooth
        return bm

    # -- 肢体：两点之间的一段锥台 ----------------------------------------
    def tube(self, role, p0, p1, r0, r1, seg=8, smooth=True):
        bm = self.bm[role]
        a, b = Vector(p0), Vector(p1)
        d = b - a
        if d.length < 1e-4:
            return bm
        d.normalize()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.95 else Vector((0, 1, 0))
        u = d.cross(up).normalized()
        v = d.cross(u).normalized()
        lo, hi = [], []
        for i in range(seg):
            ang = 2 * math.pi * i / seg
            off = u * (math.cos(ang)) + v * (math.sin(ang))
            lo.append(bm.verts.new(a + off * r0))
            hi.append(bm.verts.new(b + off * r1))
        for i in range(seg):
            j = (i + 1) % seg
            f = bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
            f.smooth = smooth
        bm.faces.new(list(reversed(lo))).smooth = smooth
        bm.faces.new(hi).smooth = smooth
        return bm

    # -- 尖角：base 平面上的圆到一点 --------------------------------------
    def cone(self, role, base, tip, r, seg=8, axis=(0, 0, 1)):
        bm = self.bm[role]
        a, t = Vector(base), Vector(tip)
        d = (t - a).normalized()
        up = Vector((0, 0, 1)) if abs(d.z) < 0.95 else Vector((0, 1, 0))
        u = d.cross(up).normalized()
        v = d.cross(u).normalized()
        ring = []
        for i in range(seg):
            ang = 2 * math.pi * i / seg
            ring.append(bm.verts.new(a + (u * math.cos(ang) + v * math.sin(ang)) * r))
        apex = bm.verts.new(t)
        for i in range(seg):
            j = (i + 1) % seg
            bm.faces.new((ring[i], ring[j], apex))
        bm.faces.new(list(reversed(ring)))
        return bm

    # -- 薄片（披风/盾面/刀身）：带锥化与错切 -------------------------------
    def slab(self, role, loc, size, rot=(0, 0, 0), taper=(1, 1), shift=(0, 0), bevel=0.8):
        return self.box(role, loc, size, rot=rot, bevel=bevel, taper=taper, shift=shift)


# ---------------------------------------------------------------- 通用零件
def humanoid_legs(K, y=9.0, hip=56.0, foot=3.0):
    """一对朝前的腿：靴 + 胫甲 + 大腿。返回胯部 z。"""
    for s in (-1, 1):
        K.box("dark", (3, s * y, foot + 5), (21, 13, 11), bevel=2.2)
        K.tube("body", (0, s * y, foot + 10), (0, s * y * 0.95, hip * 0.66), 6.4, 5.2)
        K.sph("trim", (2.5, s * y, hip * 0.66), 6.2, squash=(1, 1, 0.85))
        K.tube("dark", (0, s * y * 0.95, hip * 0.68), (0, s * y * 0.9, hip), 7.6, 7.0)


def pauldrons(K, z, y, r=6.5, role="body"):
    for s in (-1, 1):
        K.sph(role, (0, s * y, z), r, squash=(1.15, 1.05, 0.72))
        K.box("trim", (0, s * y, z - r * 0.3), (r * 1.3, r * 1.45, 1.4), bevel=0.5,
              taper=(0.9, 0.9))


def eyes(K, x, y, z, size=(1.6, 3.2, 2.0), dy=4.0):
    for s in (-1, 1):
        K.box("glow", (x, s * dy, z), size, bevel=0.4)


# ---------------------------------------------------------------- 角色
# 比例基准（整体高 100）：脚 0 / 腿到 46 / 腰 52 / 躯干 55~80 / 肩 78 / 头 82~96。
# 头高 14、肩宽 34、臂半径 4.5 —— 这三条决定了俯视角下"像个人"。
def build_knight(K):
    """玩家：蓝甲枪骑士。披风 + 金色盔冠 + 胸口能量核 + 右手短枪。"""
    for s in (-1, 1):
        K.box("dark", (3, s * 9, 6), (20, 13, 12), bevel=2.2)          # 战靴
        K.tube("body", (0, s * 9, 12), (0, s * 9, 32), 5.6, 4.8)       # 胫甲
        K.sph("trim", (3, s * 9, 32), 5.0, squash=(1, 1, 0.8))         # 护膝
        K.tube("dark", (0, s * 9, 34), (0, s * 8.5, 48), 6.4, 5.8)     # 大腿
    K.cyl("body", (0, 0, 50), 14.5, 12.0, 11, seg=12)                  # 战裙
    K.box("body", (0, 0, 68), (22, 16, 25), bevel=3.0, taper=(1.5, 1.3))  # 上宽下窄
    K.box("trim", (0, 0, 56), (19, 14, 3.5), bevel=1.0)                # 腰带
    K.box("glow", (12.6, 0, 70), (2.0, 5.5, 7.5), bevel=0.8)           # 能量核
    pauldrons(K, 78, 15.5, 6.5)
    for s in (-1, 1):
        K.tube("dark", (2, s * 16, 76), (8, s * 15, 54), 4.4, 3.6)
        K.sph("dark", (10, s * 15, 51), 4.0)
    K.cyl("dark", (0, 0, 82), 4.2, 4.2, 5, seg=8)
    K.box("body", (1, 0, 90), (13, 14, 15), bevel=3.2, taper=(0.9, 0.9))
    K.box("glow", (7.6, 0, 90), (2, 10, 3), bevel=0.6)                 # 面甲缝
    K.slab("trim", (-3, 0, 101), (4, 5, 13), taper=(1.7, 0.35), shift=(-2, 0))
    K.slab("dark", (-11, 0, 64), (3.0, 20, 38), taper=(1.3, 1.0), shift=(-7, 0))
    K.box("trim", (-6, 0, 78), (6, 24, 2.6), bevel=0.7)                # 披风扣
    # 短枪：右手持，枪口局部 (42,13,48) → 世界 (88,27,9)
    K.box("dark", (21, 13, 48), (18, 6, 6.5), bevel=1.2)
    K.cyl("trim", (33, 13, 48.5), 2.2, 1.9, 10, seg=8, rot=(0, 90, 0))
    K.box("dark", (17, 13, 43), (5.5, 5, 8), bevel=1.2)
    K.box("glow", (21, 13, 51.6), (9, 2, 1.2), bevel=0.4)


def build_slime(K):
    """凝胶：一坨会呼吸的圆顶，底部一圈暗色裙边，正面一张发光嘴。"""
    K.sph("body", (0, 0, 30), 33, squash=(1.0, 1.0, 0.95), seg=14, rings=9)
    K.cyl("dark", (0, 0, 5), 30, 33, 8, seg=14)
    for s in (-1, 1):
        K.sph("glow", (32, s * 12, 42), 6.6, squash=(0.9, 1.0, 1.15))
    K.slab("glow", (31, 0, 20), (4.5, 26, 4), taper=(1, 0.7))
    for (yy, rr, zz) in ((-26, 6.5, 26), (26, 5.5, 22), (10, 4.5, 55)):
        K.sph("body", (5, yy, zz), rr, squash=(1, 1, 0.8))


def build_runner(K):
    """尖啸者：细长前倾的骨架，两条长爪，头部是一张裂开的竖口。"""
    for s in (-1, 1):
        K.tube("dark", (0, s * 8, 3), (0, s * 8, 30), 3.8, 3.0)
        K.box("dark", (4, s * 8, 2), (12, 7, 5), bevel=1.2)
    K.sph("body", (1, 0, 40), 17, squash=(1.4, 0.85, 1.0))
    K.slab("body", (12, 0, 54), (16, 17, 17), taper=(0.5, 0.45), rot=(0, -22, 0))
    K.slab("glow", (21, 0, 51), (2.4, 4, 13), rot=(0, -22, 0))
    for s in (-1, 1):
        K.cone("body", (4, s * 7, 66), (-4, s * 13, 84), 3.8)
        K.tube("trim", (10, s * 11, 46), (26, s * 17, 26), 2.8, 1.4)
        K.cone("trim", (26, s * 17, 26), (35, s * 19, 15), 1.6)
        K.box("dark", (16, s * 6, 47), (9, 3.5, 5), bevel=0.7, rot=(0, 20, 0))


def build_grunt(K):
    """刀兵：桶身 + 方盔 + 一柄缺口大刀。造型目标"一眼看出它要贴脸"。"""
    for s in (-1, 1):
        K.box("dark", (2, s * 10, 7), (20, 14, 14), bevel=2.2)
        K.tube("body", (0, s * 10, 12), (0, s * 9, 38), 6.4, 5.6)
    K.box("body", (0, 0, 54), (24, 17, 28), bevel=3.0, taper=(1.5, 1.3))
    K.box("dark", (0, 0, 41), (25, 18, 5.5), bevel=1.3)      # 腰带
    K.box("trim", (2, 0, 46), (7, 12, 9), bevel=1.2)         # 护裆
    pauldrons(K, 68, 15.5, 6.2, role="dark")
    for s in (-1, 1):
        K.tube("dark", (2, s * 16, 66), (14, s * 16, 44), 4.4, 3.6)
        K.sph("body", (16, s * 16, 41), 4.4)
    K.box("body", (0, 0, 78), (16, 16, 14), bevel=2.8, taper=(0.95, 0.95))
    K.box("body", (0, 0, 85), (17, 17, 9), bevel=1.8, taper=(0.8, 0.8))   # 头盔
    K.box("glow", (8.8, 0, 78), (2.0, 10, 3), bevel=0.6)
    # 刀：右手垂下，刀身朝前下
    K.cyl("dark", (16, 17, 42), 2.2, 2.0, 24, seg=8, rot=(0, 58, 0))
    K.slab("trim", (31, 17, 30), (3.5, 7.5, 26), rot=(0, -32, 0), taper=(1.45, 0.5), bevel=0.7)
    K.box("trim", (20, 17, 41), (6, 8, 3.5), bevel=0.9)


def build_brute(K):
    """巨兽：驼背的肉山，两条垂到地上的手臂，肩背一排骨刺。"""
    for s in (-1, 1):
        K.tube("body", (-2, s * 15, 4), (-2, s * 17, 28), 9.5, 8.0)
        K.tube("dark", (2, s * 22, 54), (4, s * 27, 28), 8.5, 7.5)
        K.sph("body", (6, s * 28, 22), 10.5, squash=(1, 0.95, 1.0))
    K.sph("body", (0, 0, 46), 29, squash=(1.15, 1.05, 0.95), seg=14, rings=9)
    K.sph("body", (-10, 0, 60), 22, squash=(1.0, 1.05, 0.82))
    K.slab("dark", (15, 0, 40), (11, 38, 26), taper=(0.7, 0.8))
    K.sph("dark", (20, 0, 60), 15, squash=(1.0, 1.0, 0.9))
    eyes(K, 33, 0, 62, size=(2, 3.6, 2.4), dy=5.5)
    for s in (-1, 1):
        K.cone("trim", (24, s * 7, 54), (35, s * 11, 58), 3.2)
        K.cone("trim", (-2, s * 13, 72), (-8, s * 20, 92), 4.2)
    K.cone("trim", (-2, 0, 78), (-8, 0, 98), 4.6)


def build_mage(K):
    """术士：一件直筒长袍 + 兜帽 + 悬浮法球。"""
    K.cyl("body", (0, 0, 36), 23, 12, 66, seg=12)
    K.cyl("dark", (0, 0, 40), 24.5, 13, 10, seg=12)
    K.sph("body", (2, 0, 72), 13, squash=(1.0, 1.0, 1.05))
    K.cone("body", (2, 0, 78), (-6, 0, 96), 13)
    K.slab("glow", (15, 0, 72), (2.4, 5, 3.5), bevel=0.5)
    K.cyl("dark", (10, 18, 40), 2.0, 1.8, 66, seg=8, rot=(0, 6, 0))
    K.sph("glow", (12, 18, 78), 6.2, seg=10, rings=7)
    K.box("trim", (0, 0, 54), (5, 26, 4.5), bevel=0.9)
    for s in (-1, 1):
        K.tube("dark", (4, s * 14, 66), (11, s * 16, 50), 4.0, 3.6)


def build_splitter(K):
    """裂魂：两个交叠的团块，中间一道竖直发光裂缝，随时要裂开。"""
    K.sph("body", (0, 0, 32), 29, squash=(1.05, 1.0, 0.98), seg=14, rings=9)
    K.sph("dark", (-15, 7, 27), 19, squash=(0.95, 0.9, 0.85))
    K.sph("dark", (-7, -13, 23), 13)
    K.slab("glow", (29, 0, 32), (6, 5, 30), taper=(1.2, 0.6))
    for s in (-1, 1):
        K.sph("glow", (26, s * 9, 42), 5.6)
        K.cone("trim", (-5, s * 14, 56), (-13, s * 21, 72), 3.6)
    K.sph("glow", (9, 0, 14), 5.4, squash=(1, 1, 0.6))


def build_shielder(K):
    """铁卫：方肩重甲，左手一面塔盾（盾是独立甲片模型，打穿会飞出去）。"""
    for s in (-1, 1):
        K.box("dark", (2, s * 11, 8), (22, 15, 16), bevel=2.6)
        K.tube("body", (0, s * 11, 14), (0, s * 10, 44), 7.4, 6.6)
    K.box("body", (0, 0, 60), (32, 24, 36), bevel=3.4, taper=(1.06, 1.02))
    K.box("dark", (0, 0, 45), (33, 25, 6), bevel=1.4)
    K.box("trim", (0, 0, 75), (33, 25, 4), bevel=1.2)       # 胸甲上缘
    pauldrons(K, 80, 16, 8.2)
    K.box("dark", (0, 0, 83), (17, 16, 7), bevel=1.8)       # 颈围
    K.box("body", (1, 0, 91), (16, 16, 13), bevel=3.0, taper=(0.88, 0.88))
    K.box("glow", (8.6, 0, 91), (1.8, 11, 3), bevel=0.6)
    K.box("trim", (1, 0, 98), (6, 3.5, 7), bevel=0.9)       # 盔顶脊
    K.tube("dark", (2, 17, 76), (14, 20, 56), 5.0, 4.2)
    K.box("body", (17, 20, 54), (8, 8, 15), bevel=1.5)


def build_warlord(K):
    """熔铁君王：一整块方铁，胸口熔缝 + 巨锤。腿短、肩巨、头小。"""
    for s in (-1, 1):
        K.box("dark", (0, s * 14, 9), (25, 19, 18), bevel=2.8)
        K.box("dark", (-2, s * 16, 28), (28, 22, 24), bevel=2.4)
    K.box("body", (0, 0, 58), (46, 42, 46), bevel=4.0, taper=(1.06, 1.06))
    K.box("dark", (0, 0, 38), (44, 40, 8), bevel=1.8)
    for s in (-1, 1):
        K.box("dark", (0, s * 23, 78), (40, 24, 20), bevel=3.0, taper=(0.9, 0.9))
        K.box("trim", (0, s * 23, 87), (30, 10, 3.5), bevel=0.9)   # 肩甲熔边
    K.box("dark", (2, 0, 88), (19, 20, 17), bevel=2.6, taper=(0.9, 0.9))
    K.box("glow", (11.6, 0, 88), (1.8, 13, 3.2), bevel=0.6)         # 目缝
    K.cone("dark", (0, 0, 96), (0, 0, 110), 7.5)                    # 盔顶
    # 巨锤：锤头往外甩，俯视时是剪影的一部分
    K.tube("dark", (-4, 22, 34), (-10, 30, 62), 4.6, 3.8, seg=8)
    K.box("dark", (-8, 34, 26), (26, 20, 22), bevel=2.6)
    K.box("trim", (-8, 34, 28), (18, 24, 6), bevel=1.0)


def build_tyrant(K):
    """终焉君王：下半个君王的铁，上半个领主的袍与尖冠，肩外一颗法球。"""
    for s in (-1, 1):
        K.box("dark", (0, s * 13, 8), (23, 17, 16), bevel=2.6)
    K.cyl("dark", (0, 0, 30), 27, 24, 22, seg=12)
    K.box("body", (0, 0, 60), (31, 30, 40), bevel=3.4)
    for s in (-1, 1):
        K.box("dark", (0, s * 20, 80), (36, 18, 16), bevel=2.6, taper=(0.85, 0.85))
    K.box("trim", (0, 0, 46), (33, 32, 4.5), bevel=1.2)
    K.box("dark", (1, 0, 88), (17, 18, 15), bevel=2.6, taper=(0.9, 0.9))
    K.box("glow", (9.4, 0, 88), (1.8, 11, 3), bevel=0.6)
    K.cone("trim", (0, -6, 96), (-2, -10, 114), 3.8)
    K.cone("trim", (0, 0, 96), (0, 0, 122), 4.6)
    K.cone("trim", (0, 6, 96), (-2, 10, 114), 3.8)
    K.slab("body", (-12, 0, 38), (4.5, 27, 40), taper=(1.3, 1.0), shift=(-6, 0))
    K.sph("glow", (8, -41, 76), 6.4)                             # 法球
    K.slab("glow", (16.4, 0, 60), (2.2, 5, 18), taper=(1, 1))    # 胸口熔缝


SHEET = [
    ("knight", build_knight),
    ("slime", build_slime),
    ("runner", build_runner),
    ("grunt", build_grunt),
    ("brute", build_brute),
    ("mage", build_mage),
    ("splitter", build_splitter),
    ("shielder", build_shielder),
    ("warlord", build_warlord),
    ("tyrant", build_tyrant),
    ("archmage", None),   # 下面单独写（复用 mage 的袍子 + 更大的体型）
]


def build_archmage(K):
    """巫师领主：比术士高一倍的袍子，肩部挑起的尖角与胸口法核。"""
    K.cyl("body", (0, 0, 42), 27, 14, 80, seg=12)
    K.cyl("dark", (0, 0, 44), 28, 15, 12, seg=12)
    K.sph("body", (2, 0, 84), 15, squash=(1.0, 1.0, 1.05))
    K.cone("body", (2, 0, 90), (-8, 0, 112), 15)
    K.slab("glow", (16.5, 0, 84), (2.6, 6, 4), bevel=0.5)
    for s in (-1, 1):
        K.cone("trim", (0, s * 11, 92), (-6, s * 24, 112), 4.6)   # 肩角
        K.tube("dark", (6, s * 18, 78), (15, s * 22, 56), 4.6, 4.0)
    K.cyl("dark", (12, 24, 42), 2.2, 1.8, 84, seg=8, rot=(0, 5, 0))
    K.sph("glow", (14, 24, 90), 8.2, seg=10, rings=7)
    K.box("trim", (0, 0, 60), (6, 30, 5), bevel=1.0)
    K.slab("glow", (18, 0, 48), (2.2, 7, 22), taper=(1.4, 0.5))


SHEET[-1] = ("archmage", build_archmage)


# 盾牌单独成件：铁卫的"甲"，打穿要整块飞出去
def build_shield(K):
    """塔盾：body 是盾面本体，glow 是上面的发光条（两件一起登记为甲片）。"""
    K.slab("body", (0, 0, 42), (6, 32, 84), taper=(0.9, 0.5), shift=(-2, 0), bevel=2.2)
    K.box("body", (3.3, 0, 42), (3, 24, 62), bevel=1.2, taper=(0.72, 0.55))
    K.box("glow", (4.4, 0, 50), (2, 7, 24), bevel=0.8)
    K.box("glow", (4.4, 0, 78), (2, 16, 4), bevel=0.6)


# ---------------------------------------------------------------- 导出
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
        return 1.0
    s = 100.0 / h
    for bm in kit.bm.values():
        for v in bm.verts:
            v.co = Vector(((v.co.x - lo.x) * s, (v.co.y - lo.y) * s, (v.co.z - lo.z) * s))
    # 水平居中
    lo2, hi2 = role_bbox(kit)
    cx = (lo2.x + hi2.x) * 0.5
    cy = (lo2.y + hi2.y) * 0.5
    for bm in kit.bm.values():
        for v in bm.verts:
            v.co.x -= cx
            v.co.y -= cy
    return s


def export_role(kit, role):
    bm = kit.bm[role]
    if len(bm.faces) == 0:
        return None
    bm.normal_update()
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
    path = os.path.join(OUT, "%s_%s.obj" % (kit.name, role)).replace("\\", "/")
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True,
                          forward_axis='Y', up_axis='Z',
                          export_uv=True, export_normals=True,
                          export_materials=False, export_triangulated_mesh=True,
                          apply_modifiers=True)
    tris = sum(len(p.vertices) - 2 for p in me.polygons)
    bm.free()
    return (role, tris, os.path.getsize(path))


def setup_scene():
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 24
    sc.cycles.use_denoising = True
    sc.render.resolution_x = 960
    sc.render.resolution_y = 360
    sc.render.film_transparent = False
    if sc.world is None:
        sc.world = bpy.data.worlds.new("W")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0.025, 0.03, 0.045, 1)

    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = 'ORTHO'
    cam_data.ortho_scale = 340
    cam = bpy.data.objects.new("cam", cam_data)
    bpy.context.collection.objects.link(cam)
    # 俯角 32°：接近游戏里"从斜上方看"的读法，正视图判断不了的东西这里能看出来
    target = Vector((0, 0, 46))
    cam.location = (0, -330, 215)
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.camera = cam

    key = bpy.data.lights.new("key", type='AREA')
    key.energy = 90000
    key.size = 160
    ko = bpy.data.objects.new("key", key)
    bpy.context.collection.objects.link(ko)
    ko.location = (140, -120, 220)
    ko.rotation_euler = (target - ko.location).to_track_quat('-Z', 'Y').to_euler()

    fill = bpy.data.lights.new("fill", type='AREA')
    fill.energy = 30000
    fill.size = 200
    fo = bpy.data.objects.new("fill", fill)
    bpy.context.collection.objects.link(fo)
    fo.location = (-160, -80, 120)
    fo.rotation_euler = (target - fo.location).to_track_quat('-Z', 'Y').to_euler()
    return sc, cam


def render_preview(name):
    """把当前场景里的角色复制三份，分别转 90/50/0 度，拍一张三连图。"""
    sc, cam = setup_scene()
    objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    for i, yaw in enumerate((-90, -45, 0)):
        for o in objs:
            dup = o.copy()
            dup.data = o.data
            bpy.context.collection.objects.link(dup)
            dup.location.x += (i - 1) * 105
            dup.rotation_euler = (0, 0, math.radians(yaw))
            if i == 1:
                dup.scale = (0.999, 0.999, 0.999)
    for o in objs:
        o.hide_render = True
    sc.render.filepath = os.path.join(PREV, "%s.png" % name).replace("\\", "/")
    bpy.ops.render.render(write_still=True)
    # 清掉复制体与相机灯光，供下一个角色使用
    for o in list(bpy.context.scene.objects):
        if o.type in ('MESH', 'CAMERA', 'LIGHT'):
            bpy.data.objects.remove(o, do_unlink=True)
    sc.camera = None


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    # 先清掉上一轮的产物：角色层被合并/改名时，旧 OBJ 会作为孤儿被导入进来
    for f in os.listdir(OUT):
        if f.lower().endswith(".obj"):
            os.remove(os.path.join(OUT, f))
    report = []
    for name, builder in SHEET:
        if builder is None:
            continue
        kit = Kit(name)
        builder(kit)
        for bm in kit.bm.values():
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        normalize(kit)
        parts = []
        for role in ROLES:
            r = export_role(kit, role)
            if r:
                parts.append("%s=%dt" % (r[0], r[1]))
        report.append("%-10s %s" % (name, " ".join(parts)))
        for bm in kit.bm.values():
            if bm.is_valid:
                bm.free()
        render_preview(name)
        print("CHAR %-10s %s" % (name, " ".join(parts)))

    # 盾牌
    kit = Kit("shield_tower")
    build_shield(kit)
    for bm in kit.bm.values():
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    normalize(kit)
    parts = []
    for role in ROLES:
        r = export_role(kit, role)
        if r:
            parts.append("%s=%dt" % (r[0], r[1]))
    print("CHAR shield_tower %s" % " ".join(parts))
    render_preview("shield_tower")

    with open(os.path.join(ROOT, "Saved", "char_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(report))
    print("CHAR DONE %d models" % (len(report) + 1))


main()
