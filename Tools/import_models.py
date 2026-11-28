# -*- coding: utf-8 -*-
"""把 ArtSource/Models/*.obj（Blender 生成的角色件）导入 UE。

约定：
  - 资产进 /Game/Art/Models/<name>
  - 枢轴在脚底中心、总高 100uu、+X 朝前（Blender 侧已归一化，导入不做任何变换）
  - 材质槽只留一个占位（M_Base），运行时由 FSUtil::MakeMID 按角色换 MID 上色
跑法：
  UnrealEditor-Cmd.exe <abs uproject> -run=pythonscript -script="<abs this>" \
     -nullrhi -nosplash -nop4 -stdout
"""
import os
import unreal

ROOT = r"G:/Epic/UnrealProjects/FantasyShooter58"
SRC = os.path.join(ROOT, "ArtSource", "Models")
MESH_DST = "/Game/Art/Models"
PLACEHOLDER = "/Game/Materials/M_Base"
RPT = os.path.join(ROOT, "Saved", "import_models.txt")

_lines = []


def log(msg):
    _lines.append(str(msg))
    print("[FSCHARIMP] %s" % msg, flush=True)


def flush():
    with open(RPT, "w", encoding="utf-8") as f:
        f.write("\n".join(_lines))


def main():
    if not os.path.isdir(SRC):
        log("source missing %s" % SRC)
        flush()
        return

    stems = sorted(f[:-4] for f in os.listdir(SRC) if f.lower().endswith(".obj"))
    log("found %d obj" % len(stems))

    tasks = []
    for stem in stems:
        t = unreal.AssetImportTask()
        t.set_editor_property("filename", os.path.join(SRC, stem + ".obj"))
        t.set_editor_property("destination_path", MESH_DST)
        t.set_editor_property("destination_name", stem)
        t.set_editor_property("automated", True)
        t.set_editor_property("replace_existing", True)
        t.set_editor_property("save", True)
        tasks.append(t)

    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    log("import tasks done: %d" % len(tasks))

    # 清孤儿
    want = set(stems)
    if unreal.EditorAssetLibrary.does_directory_exist(MESH_DST):
        for a in unreal.EditorAssetLibrary.list_assets(MESH_DST, recursive=False):
            short = a.split("/")[-1].split(".")[0]
            if short not in want:
                unreal.EditorAssetLibrary.delete_asset(a)
                log("removed stray %s" % short)

    mat = None
    if unreal.EditorAssetLibrary.does_asset_exist(PLACEHOLDER):
        mat = unreal.EditorAssetLibrary.load_asset(PLACEHOLDER)

    ok, bad = 0, 0
    for stem in stems:
        path = MESH_DST + "/" + stem
        if not unreal.EditorAssetLibrary.does_asset_exist(path):
            log("MISSING %s" % stem)
            bad += 1
            continue
        mesh = unreal.EditorAssetLibrary.load_asset(path)
        if mat:
            try:
                old = mesh.get_editor_property("static_materials")
                sm = unreal.StaticMaterial()
                sm.set_editor_property("material_interface", mat)
                name = old[0].get_editor_property("material_slot_name") if old else "ColorMap"
                sm.set_editor_property("material_slot_name", name)
                mesh.set_editor_property("static_materials", [sm])
            except Exception as e:
                log("warn material %s: %s" % (stem, e))
        unreal.EditorAssetLibrary.save_asset(path)

        b = mesh.get_bounds()
        e, o = b.box_extent, b.origin
        log("%-26s ext=%.1f,%.1f,%.1f origin=%.1f,%.1f,%.1f tris=%d" % (
            stem, e.x, e.y, e.z, o.x, o.y, o.z, mesh.get_num_triangles(0)))
        ok += 1

    log("SUMMARY ok=%d bad=%d" % (ok, bad))
    flush()


main()
