#!/usr/bin/env python3
"""Blender 5.3 无头渲染 3D 篮球半场与战术棋子（输出 1016×1035 30fps 舞台视频）。

用法（由 Blender 调用）：
    blender -b -P scripts/render_3d_blender.py -- \
        --playbook "产出/西班牙挡拆/playbook.json" \
        --timings "产出/西班牙挡拆/_render_cache/timings_3d.json" \
        --out "产出/西班牙挡拆/_render_cache/stage_3d.mp4"
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

FPS = 30
STAGE_W = 1016
STAGE_H = 1035

CAM_PRESETS = {
    "top_overview": ((0.0, -11.5, 13.5), (0.0, 1.4, 0.0)),
    "top_45": ((6.2, -9.6, 7.2), (0.2, 1.8, 0.3)),
    "screen_closeup": ((4.2, -5.8, 4.8), (0.3, 2.0, 0.4)),
    "baseline_low": ((-5.8, -6.2, 4.2), (0.0, 2.2, 0.4)),
    "wing_side": ((-7.6, -4.5, 5.6), (0.0, 1.8, 0.3)),
}


def map_2d_to_3d(x2d: float, y2d: float) -> tuple[float, float]:
    """把 2D 舞台坐标 (x: 48..968, y: 48..842) 映射到 3D 半场米制坐标。"""
    x3 = (x2d - 508.0) * (15.0 / 920.0)
    y3 = (460.0 - y2d) * (14.0 / 820.0)
    return x3, y3


def interp_player_2d(p: dict, t: float) -> tuple[float, float]:
    pt = p.get("pathType", "none")
    if pt == "none" or t <= 0:
        return p["x"], p["y"]
    if t >= 1:
        return p["endX"], p["endY"]
    if pt == "line":
        return p["x"] + (p["endX"] - p["x"]) * t, p["y"] + (p["endY"] - p["y"]) * t
    if pt == "curve":
        u = 1.0 - t
        return (
            u * u * p["x"] + 2 * u * t * p["cx"] + t * t * p["endX"],
            u * u * p["y"] + 2 * u * t * p["cy"] + t * t * p["endY"],
        )
    if pt == "polyline":
        if t < 0.5:
            k = t * 2.0
            return p["x"] + (p["viaX"] - p["x"]) * k, p["y"] + (p["viaY"] - p["y"]) * k
        k = (t - 0.5) * 2.0
        return p["viaX"] + (p["endX"] - p["viaX"]) * k, p["viaY"] + (p["endY"] - p["viaY"]) * k
    return p["x"], p["y"]


def ease_in_out_quad(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 2 * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 2) / 2


def make_mat(name: str, rgba: tuple[float, float, float, float], roughness: float = 0.25, metallic: float = 0.0, coat: float = 0.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    return mat


def make_hardwood_mat() -> bpy.types.Material:
    """4B 体育杂志工程风：纯净高亮白球场底 + 细腻浅蓝灰工程方格线。"""
    mat = bpy.data.materials.new(name="Court4BSurface")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 0.28

    tex_coord = nodes.new("ShaderNodeTexCoord")
    brick = nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Scale"].default_value = 9.0
    brick.inputs["Mortar Size"].default_value = 0.012
    brick.inputs["Color1"].default_value = (0.97, 0.98, 0.99, 1.0)
    brick.inputs["Color2"].default_value = (0.94, 0.96, 0.98, 1.0)
    brick.inputs["Mortar"].default_value = (0.80, 0.85, 0.91, 1.0)
    links.new(tex_coord.outputs["Object"], brick.inputs["Vector"])
    links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def add_line_strip(name: str, pts: list[tuple[float, float]], width: float, z: float, mat: bpy.types.Material) -> None:
    curve_data = bpy.data.curves.new(name=name, type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = width / 2.0
    spline = curve_data.splines.new("POLY")
    spline.points.add(len(pts) - 1)
    for i, (x, y) in enumerate(pts):
        spline.points[i].co = (x, y, z, 1.0)
    obj = bpy.data.objects.new(name, curve_data)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)


def build_court() -> None:
    floor_mat = make_hardwood_mat()
    paint_mat = make_mat("NavyPaint4B", (0.06, 0.14, 0.42, 1.0), roughness=0.30, coat=0.2)
    line_mat = make_mat("CourtLine4B", (0.04, 0.06, 0.12, 1.0), roughness=0.30)
    rim_mat = make_mat("RimOrange", (0.95, 0.32, 0.04, 1.0), roughness=0.20, metallic=0.3, coat=0.5)
    glass_mat = make_mat("BackboardGlass", (0.85, 0.92, 1.0, 0.35), roughness=0.1)

    # 球场主体（15.6 x 14.6m，周围留出深色场边形成强烈层次对比）
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0.2, 0))
    floor = bpy.context.active_object
    floor.scale = (16.0, 15.0, 1.0)
    floor.data.materials.append(floor_mat)

    # 4B 深海藏青油漆区
    bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 4.3, 0.005))
    paint = bpy.context.active_object
    paint.scale = (4.9, 5.8, 1.0)
    paint.data.materials.append(paint_mat)

    # 边线与底线
    add_line_strip("Boundary", [(-7.5, -6.8), (7.5, -6.8), (7.5, 7.2), (-7.5, 7.2), (-7.5, -6.8)], 0.07, 0.012, line_mat)
    # 罚球区框
    add_line_strip("PaintBox", [(-2.45, 7.2), (-2.45, 1.4), (2.45, 1.4), (2.45, 7.2)], 0.06, 0.012, line_mat)
    # 罚球圈
    ft_pts = [(1.8 * math.cos(a), 1.4 + 1.8 * math.sin(a)) for a in [i * 2 * math.pi / 48 for i in range(49)]]
    add_line_strip("FTCircle", ft_pts, 0.06, 0.012, line_mat)
    # 三分线
    arc_pts = [(-6.6, 7.2), (-6.6, 3.6)]
    for i in range(41):
        ang = math.pi + i * (math.pi / 40.0)
        arc_pts.append((6.6 * math.cos(ang), 5.9 + 6.6 * math.sin(ang)))
    arc_pts.extend([(6.6, 3.6), (6.6, 7.2)])
    add_line_strip("ThreePoint", arc_pts, 0.07, 0.012, line_mat)

    # 篮架立柱、篮板、篮筐
    bpy.ops.mesh.primitive_cylinder_add(radius=0.12, depth=3.4, location=(0, 7.3, 1.7))
    bpy.context.active_object.data.materials.append(make_mat("Pole", (0.12, 0.14, 0.18, 1.0), 0.3, 0.7))

    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 6.75, 3.2))
    bb = bpy.context.active_object
    bb.scale = (1.8, 0.06, 1.05)
    bb.data.materials.append(glass_mat)

    bpy.ops.mesh.primitive_torus_add(major_radius=0.24, minor_radius=0.025, location=(0, 6.35, 3.05))
    bpy.context.active_object.data.materials.append(rim_mat)


def create_piece(pid: str, off_mat: bpy.types.Material, def_mat: bpy.types.Material, cap_mat: bpy.types.Material) -> bpy.types.Object:
    """精致倒角多层战术棋子 + 顶部平贴印字（不浮空）。"""
    is_off = pid.startswith("O")
    mat = off_mat if is_off else def_mat
    ring_mat = make_mat(f"Ring_{pid}", (0.98, 0.98, 1.0, 1.0), roughness=0.2)

    # 底座加重圆盘
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.44, depth=0.14, location=(0, 0, 0.07))
    base = bpy.context.active_object
    base.name = f"Piece_{pid}"
    base.data.materials.append(mat)

    # 白色金属装饰环
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.40, depth=0.05, location=(0, 0, 0.165))
    ring = bpy.context.active_object
    ring.data.materials.append(ring_mat)
    ring.parent = base

    # 锥形主体
    bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.38, radius2=0.31, depth=0.58, location=(0, 0, 0.48))
    body = bpy.context.active_object
    body.data.materials.append(mat)
    body.parent = base

    # 顶部圆盖
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.32, depth=0.06, location=(0, 0, 0.78))
    top_cap = bpy.context.active_object
    top_cap.data.materials.append(mat)
    top_cap.parent = base

    # 顶部平贴印字（紧贴 z=0.812，零浮空）
    bpy.ops.object.text_add(location=(0, -0.17, 0.812))
    txt = bpy.context.active_object
    txt.data.body = pid[1:]
    txt.data.size = 0.50
    txt.data.extrude = 0.008
    txt.data.align_x = "CENTER"
    txt.data.materials.append(cap_mat)
    txt.parent = base
    return base


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--playbook", required=True)
    parser.add_argument("--timings", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    pb = json.loads(Path(args.playbook).read_text(encoding="utf-8"))
    timings = json.loads(Path(args.timings).read_text(encoding="utf-8"))
    beat_timings = timings["beats"]
    total_frames = int(timings["total_stage_frames"])

    # 清空默认场景
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    # 设置渲染引擎（兼容 Blender 4.x / 5.x EEVEE）
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            break
        except Exception:
            continue

    frames_dir = Path(args.out).resolve().parent / "frames_3d"
    frames_dir.mkdir(parents=True, exist_ok=True)
    scene.render.resolution_x = STAGE_W
    scene.render.resolution_y = STAGE_H
    scene.render.fps = FPS
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 92
    scene.render.filepath = str(frames_dir / "frame_")

    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = 16

    # 低环境光深石板蓝背景，让白色球场与彩色棋子强烈跳出
    world = bpy.data.worlds.new("ArenaWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (0.07, 0.10, 0.17, 1.0)
    bg.inputs[1].default_value = 0.28

    # 锐利主太阳光（打出清晰投影与立体感）+ 柔和补光
    bpy.ops.object.light_add(type="SUN", location=(6.0, -6.0, 12.0))
    sun = bpy.context.active_object
    sun.rotation_euler = (math.radians(38), math.radians(18), math.radians(25))
    sun.data.energy = 3.2
    sun.data.angle = math.radians(4.5)

    bpy.ops.object.light_add(type="AREA", location=(-6.0, -4.0, 10.0))
    fill = bpy.context.active_object
    fill.data.energy = 650
    fill.data.size = 7.0

    build_court()

    off_mat = make_mat("OffenseOrange", (0.94, 0.30, 0.03, 1.0), roughness=0.16, metallic=0.08, coat=0.75)
    def_mat = make_mat("DefenseBlue", (0.08, 0.26, 0.85, 1.0), roughness=0.16, metallic=0.08, coat=0.75)
    cap_mat = make_mat("NumberWhite", (1.0, 1.0, 1.0, 1.0), roughness=0.2)
    ball_mat = make_mat("BasketballMat", (0.98, 0.48, 0.04, 1.0), roughness=0.30, coat=0.4)

    pieces = {}
    for pid in ["O1", "O2", "O3", "O4", "O5", "D1", "D2", "D3", "D4", "D5"]:
        pieces[pid] = create_piece(pid, off_mat, def_mat, cap_mat)

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.17, location=(0, 0, 1.1))
    ball = bpy.context.active_object
    ball.name = "Basketball"
    ball.data.materials.append(ball_mat)

    # 相机 + 追踪目标空物体
    bpy.ops.object.empty_add(location=(0, 1.8, 0.4))
    cam_target = bpy.context.active_object
    bpy.ops.object.camera_add(location=(6.8, -9.8, 7.6))
    cam = bpy.context.active_object
    cam.data.lens = 34
    track = cam.constraints.new(type="TRACK_TO")
    track.target = cam_target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = cam

    scene.frame_start = 0
    scene.frame_end = max(0, total_frames - 1)

    # 逐帧插入关键帧
    for f_idx in range(total_frames):
        t = f_idx / FPS
        bt = next((x for x in beat_timings if x["start"] <= t < x["start"] + x["dur"]), beat_timings[-1])
        b = pb["beats"][bt["idx"]]
        el = t - bt["start"]
        is_paused = el >= bt["moveDur"]
        raw_t = 1.0 if is_paused else max(0.0, min(1.0, el / bt["moveDur"]))
        move_t = ease_in_out_quad(raw_t)

        # 相机机位平滑切换（每拍前 0.55s 插值过渡）
        cam_pos, tgt_pos = CAM_PRESETS.get(b.get("camera3d", "top_45"), CAM_PRESETS["top_45"])
        if bt["idx"] > 0 and el < 0.55:
            prev_b = pb["beats"][bt["idx"] - 1]
            p_cam, p_tgt = CAM_PRESETS.get(prev_b.get("camera3d", "top_45"), CAM_PRESETS["top_45"])
            ck = ease_in_out_quad(el / 0.55)
            cam.location = Vector(p_cam).lerp(Vector(cam_pos), ck)
            cam_target.location = Vector(p_tgt).lerp(Vector(tgt_pos), ck)
        else:
            cam.location = cam_pos
            cam_target.location = tgt_pos
        cam.keyframe_insert(data_path="location", frame=f_idx)
        cam_target.keyframe_insert(data_path="location", frame=f_idx)

        # 球员位置
        for pid, piece in pieces.items():
            p = b["players"].get(pid)
            active = bool(p and p.get("active"))
            piece.hide_render = not active
            piece.hide_viewport = not active
            piece.keyframe_insert(data_path="hide_render", frame=f_idx)
            for child in piece.children:
                child.hide_render = not active
                child.keyframe_insert(data_path="hide_render", frame=f_idx)
            if active:
                x2, y2 = interp_player_2d(p, move_t)
                x3, y3 = map_2d_to_3d(x2, y2)
                piece.location = (x3, y3, 0.0)
                piece.keyframe_insert(data_path="location", frame=f_idx)

        # 篮球位置（持球或抛物线传球）
        holder_id = b.get("ballHolder", "O1")
        pass_id = b.get("passTo", "")
        hp = b["players"].get(holder_id)
        pp = b["players"].get(pass_id) if pass_id else None
        if pass_id and hp and pp and move_t >= 0.35 and move_t < 0.92:
            pt = (move_t - 0.35) / 0.57
            hx2, hy2 = interp_player_2d(hp, 0.35)
            px2, py2 = interp_player_2d(pp, 0.92)
            hx3, hy3 = map_2d_to_3d(hx2, hy2)
            px3, py3 = map_2d_to_3d(px2, py2)
            bx = hx3 + (px3 - hx3) * pt
            by = hy3 + (py3 - hy3) * pt
            bz = 1.05 + 1.15 * math.sin(math.pi * pt)
        else:
            target_id = pass_id if (pass_id and move_t >= 0.92) else holder_id
            tp = b["players"].get(target_id) or hp
            tx2, ty2 = interp_player_2d(tp, move_t)
            bx, by = map_2d_to_3d(tx2, ty2)
            bx += 0.36
            by -= 0.18
            bz = 1.05
        ball.location = (bx, by, bz)
        ball.keyframe_insert(data_path="location", frame=f_idx)

    bpy.ops.render.render(animation=True)
    print(f"OK 3D stage rendered: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
