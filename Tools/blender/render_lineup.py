# -*- coding: utf-8 -*-
"""把 ArtSource/Models 里的角色件按兵种排成一列，渲一张彩色花名册。

用途：一眼看全 11 个角色的体型与配色关系（谁比谁高、谁是块状谁是团状）。
跑法：blender.exe -b --factory-startup --python Tools/blender/render_lineup.py
产物：Saved/blender_chars/_lineup.png
"""
import bpy
import os
import math
from mathutils import Vector

ROOT = r"G:/Epic/UnrealProjects/FantasyShooter58"
SRC = os.path.join(ROOT, "ArtSource", "Models")
OUT = os.path.join(ROOT, "Saved", "blender_chars", "_lineup.png")

# 与 C++ 侧的配色口径一致：body 主色 / trim 点缀 / dark 暗部 / glow 自发光
BODY = {
    "knight":    (0.22, 0.68, 0.98),
    "slime":     (0.45, 0.85, 0.50),
    "runner":    (0.85, 0.72, 0.45),
    "grunt":     (0.92, 0.32, 0.32),
    "brute":     (0.60, 0.38, 0.92),
    "mage":      (0.35, 0.85, 0.95),
    "archmage":  (0.90, 0.20, 0.55),
    "shielder":  (0.52, 0.60, 0.72),
    "splitter":  (0.62, 0.45, 0.95),
    "warlord":   (0.36, 0.31, 0.29),
    "tyrant":    (0.30, 0.16, 0.34),
}
TRIM = {
    "knight": (1.00, 0.80, 0.25), "slime": (0.95, 1.00, 0.90),
    "runner": (1.00, 0.95, 0.70), "grunt": (1.00, 0.75, 0.35),
    "brute": (0.95, 0.85, 1.00), "mage": (0.95, 0.95, 1.00),
    "archmage": (1.00, 0.90, 0.45), "shielder": (0.95, 0.78, 0.30),
    "splitter": (0.70, 1.00, 0.78), "warlord": (1.00, 0.42, 0.12),
    "tyrant": (1.00, 0.55, 0.25),
}
ORDER = ["slime", "runner", "grunt", "splitter", "brute", "mage",
         "shielder", "knight", "archmage", "warlord", "tyrant"]
ROLES = ("body", "trim", "dark", "steel", "skin", "glow")


def mat_for(name, role):
    key = "%s_%s" % (name, role)
    m = bpy.data.materials.get(key)
    if m:
        return m
    m = bpy.data.materials.new(key)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    base = BODY.get(name, (0.5, 0.5, 0.55))
    if role == "trim":
        base = TRIM.get(name, (0.9, 0.7, 0.3))
    elif role == "dark":
        base = tuple(c * 0.30 for c in base)
    elif role == "steel":
        base = tuple(0.55 * c + 0.28 for c in base)
    elif role == "skin":
        base = (0.90, 0.84, 0.76)
    elif role == "glow":
        base = tuple(min(1.0, c * 1.15 + 0.12) for c in TRIM.get(name, (1, 0.9, 0.5)))
    bsdf.inputs["Base Color"].default_value = (base[0], base[1], base[2], 1)
    bsdf.inputs["Roughness"].default_value = 0.55 if role != "glow" else 0.35
    if role == "glow":
        bsdf.inputs["Emission Color"].default_value = (base[0], base[1], base[2], 1)
        bsdf.inputs["Emission Strength"].default_value = 0.8
    return m


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene

    placed = 0
    for i, name in enumerate(ORDER):
        for role in ROLES:
            path = os.path.join(SRC, "%s_%s.obj" % (name, role)).replace("\\", "/")
            if not os.path.exists(path):
                continue
            bpy.ops.wm.obj_import(filepath=path, forward_axis='Y', up_axis='Z')
            obj = bpy.context.selected_objects[-1]
            obj.data.materials.clear()
            obj.data.materials.append(mat_for(name, role))
            obj.location.x = (i - (len(ORDER) - 1) * 0.5) * 88.0
        placed += 1

    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = 'ORTHO'
    cam_data.ortho_scale = 1010
    cam = bpy.data.objects.new("cam", cam_data)
    bpy.context.collection.objects.link(cam)
    target = Vector((0, 0, 52))
    cam.location = (0, -460, 150)
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.camera = cam

    key = bpy.data.lights.new("key", type='AREA')
    key.energy = 260000
    key.size = 320
    ko = bpy.data.objects.new("key", key)
    bpy.context.collection.objects.link(ko)
    ko.location = (120, -260, 300)
    ko.rotation_euler = (Vector((0, 0, 40)) - ko.location).to_track_quat('-Z', 'Y').to_euler()

    fill = bpy.data.lights.new("fill", type='AREA')
    fill.energy = 90000
    fill.size = 400
    fo = bpy.data.objects.new("fill", fill)
    bpy.context.collection.objects.link(fo)
    fo.location = (-260, -180, 120)
    fo.rotation_euler = (Vector((0, 0, 40)) - fo.location).to_track_quat('-Z', 'Y').to_euler()

    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 40
    sc.cycles.use_denoising = True
    sc.render.resolution_x = 2000
    sc.render.resolution_y = 540
    sc.world = bpy.data.worlds.new("W")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0.022, 0.026, 0.038, 1)
    sc.render.filepath = OUT.replace("\\", "/")
    bpy.ops.render.render(write_still=True)
    print("LINEUP placed=%d -> %s" % (placed, OUT))


main()
