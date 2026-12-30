"""
COSMIC PARADOX (V15.1) — Cinema-Grade Procedural 3D Blender 4.5 LTS (bpy) VFX Engine.

Runs headless inside Blender's bundled Python:
    blender --background --factory-startup --python blender_scenes.py -- <spec_json_path>

Strict Blender 4.5 LTS API compatibility + Interstellar/MetaBallStudios visual calibration:
  - ShaderNodeTexNoise (no Musgrave), ShaderNodeMix RGBA (no MixRGB), foreach_set smooth shading.
  - AgX - Medium High Contrast + calibrated optical FOG_GLOW (threshold=1.6, mix=-0.76) — ZERO white blowouts!
  - True annulus ring geometry for Saturn & razor-sharp swirling fiery Gargantua accretion disk.
  - Moody obsidian mirror studio floor with subtle large metric grid (zero moire).
  - Dramatic crescent terminator lighting & feather-soft Fresnel atmospheric rims.
"""

from __future__ import annotations

import json
import math
import platform
import random
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Euler, Vector


# ==============================================================================
# Core Helpers & Blender 4.5 Safe Node Builders
# ==============================================================================

def hex_to_rgba(hex_str: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    h = str(hex_str or "#FFFFFF").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        r = int(h[0:2], 16) / 255.0
        g = int(h[2:4], 16) / 255.0
        b = int(h[4:6], 16) / 255.0
    except Exception:
        r, g, b = 1.0, 1.0, 1.0

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (_lin(r), _lin(g), _lin(b), alpha)


def set_smooth(obj: bpy.types.Object) -> None:
    if obj.type != "MESH" or not obj.data:
        return
    mesh = obj.data
    n = len(mesh.polygons)
    if n > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * n)
        mesh.update()


def set_socket(node: bpy.types.Node, names: str | list[str], value: Any) -> bool:
    candidates = [names] if isinstance(names, str) else names
    for name in candidates:
        sock = node.inputs.get(name)
        if sock is not None:
            sock.default_value = value
            return True
    return False


def mix_rgba_node(nodes: bpy.types.Nodes, loc=(0, 0), blend_type: str = "MIX", clamp: bool = True) -> bpy.types.Node:
    node = nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.blend_type = blend_type
    node.clamp_factor = clamp
    node.location = loc
    return node


def mix_rgba_inputs(node: bpy.types.Node):
    """Returns (Factor, A, B, Result) sockets for ShaderNodeMix(data_type='RGBA')."""
    return (node.inputs[0], node.inputs[6], node.inputs[7], node.outputs[2])


def reset_color_ramp(ramp: bpy.types.ColorRamp, stops: list[tuple[float, tuple[float, float, float, float]]]) -> None:
    """Rebuilds ColorRamp stops cleanly from scratch (never leaves stale white default stop at 1.0!)."""
    elems = ramp.elements
    while len(elems) > 2:
        elems.remove(elems[-1])
    elems[0].position = stops[0][0]
    elems[0].color = stops[0][1]
    elems[1].position = stops[-1][0]
    elems[1].color = stops[-1][1]
    for pos, col in stops[1:-1]:
        e = elems.new(pos)
        e.color = col


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def create_uv_sphere(name: str, radius: float, segments: int = 72, rings: int = 36,
                     location=(0.0, 0.0, 0.0)) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=segments, ring_count=rings, radius=radius, location=location
    )
    obj = bpy.context.active_object
    obj.name = name
    set_smooth(obj)
    return obj


def create_annulus_mesh(name: str, inner_r: float, outer_r: float, segments: int = 128,
                        rings: int = 4, location=(0.0, 0.0, 0.0)) -> bpy.types.Object:
    """Creates a true flat circular ring (annulus) mesh — NEVER produces square plane corners!"""
    verts = []
    faces = []
    for ri in range(rings + 1):
        t = ri / float(rings)
        r = inner_r + (outer_r - inner_r) * t
        for si in range(segments):
            ang = (si / float(segments)) * math.tau
            verts.append((math.cos(ang) * r, math.sin(ang) * r, 0.0))
    for ri in range(rings):
        base0 = ri * segments
        base1 = (ri + 1) * segments
        for si in range(segments):
            sn = (si + 1) % segments
            faces.append((base0 + si, base0 + sn, base1 + sn, base1 + si))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = Vector(location)
    set_smooth(obj)
    return obj


def create_camera(name: str, location=(0.0, -8.0, 1.5), target=(0.0, 0.0, 0.0),
                  lens: float = 35.0) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = lens
    cam_data.clip_start = 0.05
    cam_data.clip_end = 5000.0
    cam_obj = bpy.data.objects.new(name, cam_data)
    bpy.context.scene.collection.objects.link(cam_obj)
    cam_obj.location = Vector(location)

    tgt = bpy.data.objects.new(f"{name}_Target", None)
    bpy.context.scene.collection.objects.link(tgt)
    tgt.location = Vector(target)

    con = cam_obj.constraints.new(type="TRACK_TO")
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"

    bpy.context.scene.camera = cam_obj
    return cam_obj


def get_cam_target(cam: bpy.types.Object) -> bpy.types.Object | None:
    for con in cam.constraints:
        if con.type == "TRACK_TO":
            return con.target
    return None


def set_bezier_interpolation(obj: bpy.types.Object) -> None:
    if not obj.animation_data or not obj.animation_data.action:
        return
    for fcurve in obj.animation_data.action.fcurves:
        for kp in fcurve.keyframe_points:
            kp.interpolation = "BEZIER"
            kp.handle_left_type = "AUTO_CLAMPED"
            kp.handle_right_type = "AUTO_CLAMPED"


def add_key_light(name: str, energy: float, color=(1.0, 0.96, 0.90),
                  location=(10.0, -6.0, 6.0), target=(0.0, 0.0, 0.0),
                  angle_deg: float = 1.2, light_type: str = "SUN", size: float = 2.0) -> bpy.types.Object:
    ldata = bpy.data.lights.new(name=name, type=light_type)
    ldata.energy = energy
    ldata.color = color
    if light_type == "SUN":
        ldata.angle = math.radians(angle_deg)
    elif light_type == "AREA":
        ldata.size = size
    elif light_type == "POINT":
        ldata.shadow_soft_size = size
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    bpy.context.scene.collection.objects.link(lobj)
    lobj.location = Vector(location)
    direction = Vector(target) - Vector(location)
    if direction.length > 1e-5:
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return lobj


def configure_render_and_compositor(spec: dict[str, Any]) -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"

    width = int(spec.get("width", 1080))
    height = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 24))
    is_still = spec.get("render_mode", "frames") == "still"

    is_mac = platform.system() == "Darwin"
    use_metal = False
    if is_mac and not spec.get("force_cpu", False):
        try:
            cp = bpy.context.preferences.addons["cycles"].preferences
            cp.compute_device_type = "METAL"
            cp.get_devices()
            metal_devs = [d for d in cp.devices if d.type == "METAL"]
            if metal_devs:
                for d in cp.devices:
                    d.use = (d.type == "METAL")
                scene.cycles.device = "GPU"
                use_metal = True
        except Exception as e:
            print(f"[BLENDER] Metal init fallback to CPU: {e}")

    default_samples = (48 if is_still else 28) if use_metal else (20 if is_still else 6)
    samples = int(spec.get("samples", default_samples))

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.035 if use_metal else 0.08
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass

    scene.cycles.max_bounces = 4 if use_metal else 2
    scene.cycles.diffuse_bounces = 2 if use_metal else 1
    scene.cycles.glossy_bounces = 3 if use_metal else 1
    scene.cycles.transmission_bounces = 3 if use_metal else 2
    scene.cycles.transparent_max_bounces = 10 if use_metal else 6
    scene.cycles.volume_bounces = 0
    scene.cycles.sample_clamp_indirect = 5.0
    scene.cycles.sample_clamp_direct = 14.0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False

    if not use_metal:
        scene.render.threads_mode = "AUTO"

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.compression = 15
    scene.render.use_persistent_data = True

    # AgX — restrained cinematic exposure so blacks stay velvety and highlights roll off softly
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    for look_name in ("AgX - Medium High Contrast", "AgX - Punchy", "Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look_name
            break
        except Exception:
            continue
    scene.view_settings.exposure = float(spec.get("exposure", -0.25))
    scene.view_settings.gamma = 1.0

    # Subtle calibrated cinema bloom (NEVER floods blacks!)
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    rl = tree.nodes.new("CompositorNodeRLayers")
    rl.location = (-400, 0)

    glare = tree.nodes.new("CompositorNodeGlare")
    glare.location = (-80, 0)
    g_thresh = float(spec.get("glow_threshold", 1.8))
    g_mix = float(spec.get("glow_mix", -0.78))
    try:
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH" if use_metal else "MEDIUM"
        glare.threshold = g_thresh
        glare.size = 6
        glare.mix = g_mix
    except Exception:
        pass
    for sock_name, val in (("Threshold", g_thresh), ("Size", 6), ("Mix", g_mix)):
        if sock_name in glare.inputs:
            try:
                glare.inputs[sock_name].default_value = val
            except Exception:
                pass

    comp = tree.nodes.new("CompositorNodeComposite")
    comp.location = (520, 0)

    tree.links.new(rl.outputs["Image"], glare.inputs["Image"])
    tree.links.new(glare.outputs["Image"], comp.inputs["Image"])

    print(
        f"[BLENDER] Engine=CYCLES Device={scene.cycles.device} Metal={use_metal} "
        f"Res={width}x{height} Samples={samples} Exposure={scene.view_settings.exposure:.2f}"
    )


def build_space_world(nebula_a="#0C2052", nebula_b="#301045", nebula_strength=0.45,
                      star_scale=230.0, seed=42) -> None:
    """Rich multi-temperature deep space starfield + subtle cosmic nebula wisps."""
    world = bpy.data.worlds.new("CosmicWorld")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (seed * 0.13, seed * 0.27, seed * 0.07)
    nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])

    vor1 = nt.nodes.new("ShaderNodeTexVoronoi")
    vor1.feature = "F1"
    vor1.inputs["Scale"].default_value = star_scale
    nt.links.new(mapping.outputs["Vector"], vor1.inputs["Vector"])
    ramp1 = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(ramp1.color_ramp, [(0.0, (2.2, 2.5, 3.3, 1.0)), (0.06, (0.0, 0.0, 0.0, 1.0))])
    nt.links.new(vor1.outputs["Distance"], ramp1.inputs["Fac"])

    vor2 = nt.nodes.new("ShaderNodeTexVoronoi")
    vor2.feature = "F1"
    vor2.inputs["Scale"].default_value = star_scale * 0.34
    nt.links.new(mapping.outputs["Vector"], vor2.inputs["Vector"])
    ramp2 = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(ramp2.color_ramp, [(0.0, (5.5, 4.4, 3.0, 1.0)), (0.042, (0.0, 0.0, 0.0, 1.0))])
    nt.links.new(vor2.outputs["Distance"], ramp2.inputs["Fac"])

    noise_neb = nt.nodes.new("ShaderNodeTexNoise")
    noise_neb.noise_type = "FBM"
    noise_neb.inputs["Scale"].default_value = 3.0
    noise_neb.inputs["Detail"].default_value = 7.0
    noise_neb.inputs["Roughness"].default_value = 0.62
    noise_neb.inputs["Distortion"].default_value = 0.7
    nt.links.new(mapping.outputs["Vector"], noise_neb.inputs["Vector"])
    ramp_neb = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(ramp_neb.color_ramp, [
        (0.38, (0.002, 0.003, 0.008, 1.0)),
        (0.62, hex_to_rgba(nebula_a)),
        (0.84, hex_to_rgba(nebula_b)),
    ])
    nt.links.new(noise_neb.outputs["Fac"], ramp_neb.inputs["Fac"])

    neb_scale = mix_rgba_node(nt.nodes, blend_type="MULTIPLY")
    fac_n, a_n, b_n, res_n = mix_rgba_inputs(neb_scale)
    fac_n.default_value = 1.0
    b_n.default_value = (nebula_strength, nebula_strength, nebula_strength, 1.0)
    nt.links.new(ramp_neb.outputs["Color"], a_n)

    add_stars = mix_rgba_node(nt.nodes, blend_type="ADD", clamp=False)
    f_s, a_s, b_s, res_s = mix_rgba_inputs(add_stars)
    f_s.default_value = 1.0
    nt.links.new(ramp1.outputs["Color"], a_s)
    nt.links.new(ramp2.outputs["Color"], b_s)

    add_all = mix_rgba_node(nt.nodes, blend_type="ADD", clamp=False)
    f_a, a_a, b_a, res_a = mix_rgba_inputs(add_all)
    f_a.default_value = 1.0
    nt.links.new(res_n, a_a)
    nt.links.new(res_s, b_a)

    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(res_a, bg.inputs["Color"])

    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


# ==============================================================================
# Feathered Atmospheric Rim Builder (Zero Hard Soap-Bubble Edge!)
# ==============================================================================

def build_atmosphere_shell(name: str, parent: bpy.types.Object, radius: float,
                           color_hex: str = "#38B6FF", strength: float = 2.2) -> bpy.types.Object:
    """Thin glowing Rayleigh horizon rim that peaks just inside the limb & feathers to 0 outside."""
    atmo = create_uv_sphere(name, radius=radius, segments=72, rings=36, location=(0, 0, 0))
    atmo.parent = parent
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.42

    # Ramp peaks cleanly near 0.68 and falls back softly to 0.0 at extreme edge -> no crisp cutout ring!
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(ramp.color_ramp, [
        (0.0, (0.0, 0.0, 0.0, 1.0)),
        (0.42, (0.14, 0.14, 0.14, 1.0)),
        (0.70, (0.85, 0.85, 0.85, 1.0)),
        (0.92, (0.28, 0.28, 0.28, 1.0)),
        (1.0, (0.0, 0.0, 0.0, 1.0)),
    ])
    ramp.color_ramp.interpolation = "B_SPLINE"
    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])

    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex_to_rgba(color_hex)
    em.inputs["Strength"].default_value = strength

    mix_s = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(ramp.outputs["Color"], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(em.outputs["Emission"], mix_s.inputs[2])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix_s.outputs["Shader"], out.inputs["Surface"])

    atmo.data.materials.append(mat)
    atmo.visible_shadow = False
    return atmo


# ==============================================================================
# Reusable Photoreal Procedural 3D Celestial Body Builders
# ==============================================================================

def build_earth(name: str, loc=(0, 0, 0), radius: float = 1.0) -> bpy.types.Object:
    planet = create_uv_sphere(name, radius=radius, segments=80, rings=40, location=loc)
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.noise_type = "FBM"
    noise.inputs["Scale"].default_value = 2.6
    noise.inputs["Detail"].default_value = 12.0
    noise.inputs["Roughness"].default_value = 0.62
    noise.inputs["Distortion"].default_value = 0.35
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    col_ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(col_ramp.color_ramp, [
        (0.32, hex_to_rgba("#020D28")),
        (0.49, hex_to_rgba("#063370")),
        (0.515, hex_to_rgba("#0C5A70")),
        (0.535, hex_to_rgba("#1A4E28")),
        (0.66, hex_to_rgba("#4A5D30")),
        (0.76, hex_to_rgba("#7C6848")),
        (0.86, hex_to_rgba("#D8DDE6")),
    ])
    nt.links.new(noise.outputs["Fac"], col_ramp.inputs["Fac"])

    rough_ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(rough_ramp.color_ramp, [
        (0.50, (0.16, 0.16, 0.16, 1.0)),
        (0.53, (0.86, 0.86, 0.86, 1.0)),
    ])
    nt.links.new(noise.outputs["Fac"], rough_ramp.inputs["Fac"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.03
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(col_ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(rough_ramp.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    set_socket(bsdf, "Specular IOR Level", 0.65)

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    planet.data.materials.append(mat)

    # Wispy translucent cloud layer
    clouds = create_uv_sphere(f"{name}_Clouds", radius=radius * 1.014, segments=64, rings=32, location=(0, 0, 0))
    clouds.parent = planet
    cmat = bpy.data.materials.new(f"{name}_CloudsMat")
    cmat.use_nodes = True
    cnt = cmat.node_tree
    cnt.nodes.clear()
    ctc = cnt.nodes.new("ShaderNodeTexCoord")
    cnoise = cnt.nodes.new("ShaderNodeTexNoise")
    cnoise.noise_type = "FBM"
    cnoise.inputs["Scale"].default_value = 4.8
    cnoise.inputs["Detail"].default_value = 9.0
    cnoise.inputs["Distortion"].default_value = 1.65
    cnt.links.new(ctc.outputs["Object"], cnoise.inputs["Vector"])
    cramp = cnt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(cramp.color_ramp, [
        (0.52, (0.0, 0.0, 0.0, 1.0)),
        (0.75, (0.68, 0.68, 0.68, 1.0)),
    ])
    cnt.links.new(cnoise.outputs["Fac"], cramp.inputs["Fac"])
    ctrans = cnt.nodes.new("ShaderNodeBsdfTransparent")
    cbsdf = cnt.nodes.new("ShaderNodeBsdfPrincipled")
    cbsdf.inputs["Base Color"].default_value = (0.94, 0.96, 1.0, 1.0)
    set_socket(cbsdf, "Roughness", 0.92)
    cmix = cnt.nodes.new("ShaderNodeMixShader")
    cnt.links.new(cramp.outputs["Color"], cmix.inputs["Fac"])
    cnt.links.new(ctrans.outputs["BSDF"], cmix.inputs[1])
    cnt.links.new(cbsdf.outputs["BSDF"], cmix.inputs[2])
    cout = cnt.nodes.new("ShaderNodeOutputMaterial")
    cnt.links.new(cmix.outputs["Shader"], cout.inputs["Surface"])
    clouds.data.materials.append(cmat)
    clouds.visible_shadow = False

    build_atmosphere_shell(f"{name}_Atmo", planet, radius * 1.032, "#2DAFFF", strength=1.9)
    return planet


def build_gas_giant(name: str, loc=(0, 0, 0), radius: float = 1.5,
                    palette: str = "jupiter", has_rings: bool = False) -> bpy.types.Object:
    palettes = {
        "jupiter": ("#2C150A", "#A86634", "#E6C9A2", "#9E3B1A", "#8CCBFF"),
        "saturn": ("#42311B", "#B8945C", "#E8D2A4", "#7C643C", "#F0CF94"),
        "neptune": ("#04103B", "#1242AD", "#2A82F5", "#72C8FF", "#2EE6FF"),
        "crimson": ("#260712", "#7C1832", "#CF4E32", "#F59C54", "#FF4A6B"),
        "emerald": ("#051D22", "#0D5C5D", "#3BB09C", "#91EAD8", "#00E5C4"),
    }
    c0, c1, c2, c3, rim = palettes.get(palette, palettes["jupiter"])

    planet = create_uv_sphere(name, radius=radius, segments=80, rings=40, location=loc)
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 1.0, 4.8)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    noise_swirl = nt.nodes.new("ShaderNodeTexNoise")
    noise_swirl.noise_type = "FBM"
    noise_swirl.inputs["Scale"].default_value = 2.8
    noise_swirl.inputs["Detail"].default_value = 9.0
    noise_swirl.inputs["Distortion"].default_value = 1.8
    nt.links.new(mp.outputs["Vector"], noise_swirl.inputs["Vector"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "Z"
    wave.inputs["Scale"].default_value = 3.2
    wave.inputs["Distortion"].default_value = 5.5
    wave.inputs["Detail"].default_value = 7.0
    wave.inputs["Detail Scale"].default_value = 1.8
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

    mix_tex = nt.nodes.new("ShaderNodeMix")
    mix_tex.data_type = "FLOAT"
    mix_tex.inputs[0].default_value = 0.42
    nt.links.new(wave.outputs["Fac"], mix_tex.inputs[2])
    nt.links.new(noise_swirl.outputs["Fac"], mix_tex.inputs[3])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(ramp.color_ramp, [
        (0.16, hex_to_rgba(c0)),
        (0.42, hex_to_rgba(c1)),
        (0.68, hex_to_rgba(c2)),
        (0.88, hex_to_rgba(c3)),
    ])
    nt.links.new(mix_tex.outputs[0], ramp.inputs["Fac"])

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    set_socket(bsdf, "Roughness", 0.80)
    set_socket(bsdf, "Specular IOR Level", 0.25)

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    planet.data.materials.append(mat)

    build_atmosphere_shell(f"{name}_Atmo", planet, radius * 1.032, rim, strength=1.45)

    if has_rings:
        ring = build_planetary_rings(f"{name}_Rings", planet, radius * 1.36, radius * 2.42, palette)
        ring.rotation_euler = Euler((math.radians(17), math.radians(-11), 0.0))

    return planet


def build_planetary_rings(name: str, parent: bpy.types.Object, inner_r: float,
                          outer_r: float, palette: str = "saturn") -> bpy.types.Object:
    """True circular annulus ring mesh — zero square edges, realistic Cassini division."""
    ring = create_annulus_mesh(name, inner_r=inner_r, outer_r=outer_r, segments=144, rings=6)
    ring.parent = parent

    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    vec_math = nt.nodes.new("ShaderNodeVectorMath")
    vec_math.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], vec_math.inputs[0])

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = inner_r
    mr.inputs["From Max"].default_value = outer_r
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    mr.clamp = True
    nt.links.new(vec_math.outputs["Value"], mr.inputs["Value"])

    alpha_ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(alpha_ramp.color_ramp, [
        (0.0, (0.0, 0.0, 0.0, 1.0)),
        (0.07, (0.58, 0.58, 0.58, 1.0)),
        (0.38, (0.86, 0.86, 0.86, 1.0)),
        (0.45, (0.10, 0.10, 0.10, 1.0)),  # Cassini Division!
        (0.51, (0.80, 0.80, 0.80, 1.0)),
        (0.84, (0.56, 0.56, 0.56, 1.0)),
        (1.0, (0.0, 0.0, 0.0, 1.0)),
    ])
    nt.links.new(mr.outputs["Result"], alpha_ramp.inputs["Fac"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.inputs["Scale"].default_value = 26.0
    wave.inputs["Distortion"].default_value = 0.35
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])

    col_ramp = nt.nodes.new("ShaderNodeValToRGB")
    if palette == "neptune":
        reset_color_ramp(col_ramp.color_ramp, [(0.1, hex_to_rgba("#16326E")), (0.9, hex_to_rgba("#8CDFFF"))])
    else:
        reset_color_ramp(col_ramp.color_ramp, [
            (0.05, hex_to_rgba("#4A3A24")),
            (0.48, hex_to_rgba("#A88D60")),
            (0.92, hex_to_rgba("#E4D2AF")),
        ])
    nt.links.new(wave.outputs["Fac"], col_ramp.inputs["Fac"])

    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(col_ramp.outputs["Color"], bsdf.inputs["Base Color"])
    set_socket(bsdf, "Roughness", 0.72)

    mix_s = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(alpha_ramp.outputs["Color"], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix_s.inputs[2])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix_s.outputs["Shader"], out.inputs["Surface"])
    ring.data.materials.append(mat)
    ring.visible_shadow = False
    return ring


def build_lava_world(name: str, loc=(0, 0, 0), radius: float = 1.2) -> bpy.types.Object:
    """Obsidian volcanic exoplanet: 80% dark basalt rock + 20% branching molten magma rivers."""
    planet = create_uv_sphere(name, radius=radius, segments=80, rings=40, location=loc)
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")

    # Domain-warp Voronoi coordinates with Noise so cracks feel organic & tectonic (zero soccer-ball cells!)
    warp_noise = nt.nodes.new("ShaderNodeTexNoise")
    warp_noise.noise_type = "FBM"
    warp_noise.inputs["Scale"].default_value = 2.6
    warp_noise.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], warp_noise.inputs["Vector"])

    warp_mix = mix_rgba_node(nt.nodes, blend_type="MIX")
    wf, wa, wb, wres = mix_rgba_inputs(warp_mix)
    wf.default_value = 0.24
    nt.links.new(tc.outputs["Object"], wa)
    nt.links.new(warp_noise.outputs["Color"], wb)

    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 3.8
    nt.links.new(wres, vor.inputs["Vector"])

    # Large continental patch mask so only active tectonic regions glow!
    patch_noise = nt.nodes.new("ShaderNodeTexNoise")
    patch_noise.noise_type = "FBM"
    patch_noise.inputs["Scale"].default_value = 1.85
    patch_noise.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], patch_noise.inputs["Vector"])

    patch_mask = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(patch_mask.color_ramp, [
        (0.42, (0.0, 0.0, 0.0, 1.0)),
        (0.62, (1.0, 1.0, 1.0, 1.0)),
    ])
    nt.links.new(patch_noise.outputs["Fac"], patch_mask.inputs["Fac"])

    # Razor-thin magma fissures
    crack_ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(crack_ramp.color_ramp, [
        (0.0, (1.0, 1.0, 1.0, 1.0)),
        (0.018, (0.75, 0.75, 0.75, 1.0)),
        (0.042, (0.0, 0.0, 0.0, 1.0)),
    ])
    nt.links.new(vor.outputs["Distance"], crack_ramp.inputs["Fac"])

    masked_crack = nt.nodes.new("ShaderNodeMath")
    masked_crack.operation = "MULTIPLY"
    nt.links.new(crack_ramp.outputs["Color"], masked_crack.inputs[0])
    nt.links.new(patch_mask.outputs["Color"], masked_crack.inputs[1])

    lava_col = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(lava_col.color_ramp, [
        (0.0, (1.0, 0.75, 0.22, 1.0)),
        (0.016, (1.0, 0.16, 0.01, 1.0)),
        (0.040, (0.18, 0.012, 0.004, 1.0)),
    ])
    nt.links.new(vor.outputs["Distance"], lava_col.inputs["Fac"])

    em_mult = nt.nodes.new("ShaderNodeMath")
    em_mult.operation = "MULTIPLY"
    em_mult.inputs[1].default_value = 5.2
    nt.links.new(masked_crack.outputs["Value"], em_mult.inputs[0])

    # Deep volcanic basalt albedo + heavy bump relief
    rock_noise = nt.nodes.new("ShaderNodeTexNoise")
    rock_noise.noise_type = "MULTIFRACTAL"
    rock_noise.inputs["Scale"].default_value = 6.2
    rock_noise.inputs["Detail"].default_value = 11.0
    nt.links.new(tc.outputs["Object"], rock_noise.inputs["Vector"])

    rock_col = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(rock_col.color_ramp, [
        (0.25, (0.018, 0.015, 0.016, 1.0)),
        (0.75, (0.09, 0.065, 0.055, 1.0)),
    ])
    nt.links.new(rock_noise.outputs["Fac"], rock_col.inputs["Fac"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.65
    bump.inputs["Distance"].default_value = 0.06
    nt.links.new(rock_noise.outputs["Fac"], bump.inputs["Height"])

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(rock_col.outputs["Color"], bsdf.inputs["Base Color"])
    set_socket(bsdf, "Roughness", 0.88)
    nt.links.new(lava_col.outputs["Color"], bsdf.inputs["Emission Color"])
    nt.links.new(em_mult.outputs["Value"], bsdf.inputs["Emission Strength"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    planet.data.materials.append(mat)

    build_atmosphere_shell(f"{name}_Atmo", planet, radius * 1.036, "#FF4A14", strength=2.2)
    return planet


def build_ice_world(name: str, loc=(0, 0, 0), radius: float = 1.2) -> bpy.types.Object:
    planet = create_uv_sphere(name, radius=radius, segments=80, rings=40, location=loc)
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 5.5
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.noise_type = "FBM"
    noise.inputs["Scale"].default_value = 4.2
    noise.inputs["Detail"].default_value = 10.0
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    col = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(col.color_ramp, [
        (0.0, hex_to_rgba("#093B5E")),
        (0.05, hex_to_rgba("#52B8E0")),
        (0.28, hex_to_rgba("#D6EEFA")),
    ])
    nt.links.new(vor.outputs["Distance"], col.inputs["Fac"])

    em_ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(em_ramp.color_ramp, [
        (0.0, (1.6, 1.6, 1.6, 1.0)),
        (0.04, (0.0, 0.0, 0.0, 1.0)),
    ])
    nt.links.new(vor.outputs["Distance"], em_ramp.inputs["Fac"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.42
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(col.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Emission Color"].default_value = hex_to_rgba("#00D8FF")
    nt.links.new(em_ramp.outputs["Color"], bsdf.inputs["Emission Strength"])
    set_socket(bsdf, "Roughness", 0.28)
    set_socket(bsdf, "Coat Weight", 0.6)
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    planet.data.materials.append(mat)

    build_atmosphere_shell(f"{name}_Atmo", planet, radius * 1.032, "#62E0FF", strength=1.7)
    return planet


def build_star(name: str, loc=(0, 0, 0), radius: float = 1.6,
               color_core="#FFEBA6", color_mid="#FF6E14", color_edge="#8C0D04",
               strength: float = 4.2, frame_end: int = 240) -> bpy.types.Object:
    star = create_uv_sphere(name, radius=radius, segments=80, rings=40, location=loc)
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.noise_dimensions = "4D"
    noise.noise_type = "FBM"
    noise.inputs["Scale"].default_value = 5.4
    noise.inputs["Detail"].default_value = 11.0
    noise.inputs["Distortion"].default_value = 1.35
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

    noise.inputs["W"].default_value = 0.0
    noise.inputs["W"].keyframe_insert("default_value", frame=1)
    noise.inputs["W"].default_value = 2.2
    noise.inputs["W"].keyframe_insert("default_value", frame=frame_end)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(ramp.color_ramp, [
        (0.28, hex_to_rgba(color_edge)),
        (0.55, hex_to_rgba(color_mid)),
        (0.78, hex_to_rgba(color_core)),
    ])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])

    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = strength

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    star.data.materials.append(mat)
    star.visible_shadow = False

    # Soft limb glow corona (subtle feather — zero sharp outer bubble!)
    build_atmosphere_shell(f"{name}_Corona", star, radius * 1.075, color_mid, strength=1.8)
    return star


def build_neutron_star(name: str, loc=(0, 0, 0), radius: float = 0.45,
                       frame_end: int = 240) -> bpy.types.Object:
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(loc)

    core = create_uv_sphere(f"{name}_Core", radius=radius, segments=48, rings=24, location=(0, 0, 0))
    core.parent = root
    mat = bpy.data.materials.new(f"{name}_CoreMat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = hex_to_rgba("#9EEFFF")
    em.inputs["Strength"].default_value = 6.5
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    core.data.materials.append(mat)

    build_atmosphere_shell(f"{name}_Halo", core, radius * 1.18, "#00D8FF", strength=2.6)

    # Twin feathered relativistic pulsar beams (open-ended cylinders tapered to 0 alpha!)
    for sign, label in ((1, "N"), (-1, "S")):
        bpy.ops.mesh.primitive_cone_add(
            vertices=40, radius1=radius * 0.14, radius2=radius * 1.25,
            depth=radius * 9.0, end_fill_type="NOTHING",
            location=(0, 0, sign * radius * 4.65),
        )
        jet = bpy.context.active_object
        jet.name = f"{name}_Jet_{label}"
        jet.parent = root
        if sign < 0:
            jet.rotation_euler = Euler((math.pi, 0.0, 0.0))
        set_smooth(jet)

        jmat = bpy.data.materials.new(f"{name}_JetMat_{label}")
        jmat.use_nodes = True
        jnt = jmat.node_tree
        jnt.nodes.clear()
        jtc = jnt.nodes.new("ShaderNodeTexCoord")
        jsep = jnt.nodes.new("ShaderNodeSeparateXYZ")
        jnt.links.new(jtc.outputs["Generated"], jsep.inputs["Vector"])

        # Smooth longitudinal fade (0 at tip -> peak near base -> 0 into core)
        jramp = jnt.nodes.new("ShaderNodeValToRGB")
        reset_color_ramp(jramp.color_ramp, [
            (0.0, (0.0, 0.0, 0.0, 1.0)),
            (0.08, (0.65, 0.65, 0.65, 1.0)),
            (0.55, (0.28, 0.28, 0.28, 1.0)),
            (0.95, (0.0, 0.0, 0.0, 1.0)),
        ])
        jramp.color_ramp.interpolation = "B_SPLINE"
        jnt.links.new(jsep.outputs["Z"], jramp.inputs["Fac"])

        jlw = jnt.nodes.new("ShaderNodeLayerWeight")
        jlw.inputs["Blend"].default_value = 0.55
        jedge = jnt.nodes.new("ShaderNodeMath")
        jedge.operation = "SUBTRACT"
        jedge.inputs[0].default_value = 1.0
        jnt.links.new(jlw.outputs["Facing"], jedge.inputs[1])
        jpow = jnt.nodes.new("ShaderNodeMath")
        jpow.operation = "POWER"
        jpow.inputs[1].default_value = 2.0
        jnt.links.new(jedge.outputs["Value"], jpow.inputs[0])

        jmul = jnt.nodes.new("ShaderNodeMath")
        jmul.operation = "MULTIPLY"
        jnt.links.new(jramp.outputs["Color"], jmul.inputs[0])
        jnt.links.new(jpow.outputs["Value"], jmul.inputs[1])

        jtrans = jnt.nodes.new("ShaderNodeBsdfTransparent")
        jem = jnt.nodes.new("ShaderNodeEmission")
        jem.inputs["Color"].default_value = hex_to_rgba("#38E8FF")
        jem.inputs["Strength"].default_value = 4.6
        jmix = jnt.nodes.new("ShaderNodeMixShader")
        jnt.links.new(jmul.outputs["Value"], jmix.inputs["Fac"])
        jnt.links.new(jtrans.outputs["BSDF"], jmix.inputs[1])
        jnt.links.new(jem.outputs["Emission"], jmix.inputs[2])
        jout = jnt.nodes.new("ShaderNodeOutputMaterial")
        jnt.links.new(jmix.outputs["Shader"], jout.inputs["Surface"])
        jet.data.materials.append(jmat)
        jet.visible_shadow = False

    root.rotation_euler = Euler((math.radians(22), math.radians(15), 0.0))
    root.keyframe_insert("rotation_euler", frame=1)
    root.rotation_euler = Euler((math.radians(22), math.radians(15), math.radians(360 * 3)))
    root.keyframe_insert("rotation_euler", frame=frame_end)
    return root


def _build_accretion_material(name: str, inner_r: float, outer_r: float,
                              frame_end: int = 240, strength: float = 3.8,
                              color_mode: str = "gargantua", is_arch: bool = False) -> bpy.types.Material:
    """High-contrast Interstellar Gargantua plasma filaments (fiery gold/orange/crimson streaks on void black)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    mp.inputs["Rotation"].default_value = (0.0, 0.0, 0.0)
    mp.inputs["Rotation"].keyframe_insert("default_value", frame=1)
    mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(320.0))
    mp.inputs["Rotation"].keyframe_insert("default_value", frame=frame_end)

    vlen = nt.nodes.new("ShaderNodeVectorMath")
    vlen.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], vlen.inputs[0])

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = inner_r
    mr.inputs["From Max"].default_value = outer_r
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    mr.clamp = True
    nt.links.new(vlen.outputs["Value"], mr.inputs["Value"])

    # Silky sweeping Interstellar plasma filaments (smooth concentric shear, zero jittery ripples!)
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.rings_direction = "Z"
    wave.inputs["Scale"].default_value = 1.65 if not is_arch else 1.85
    wave.inputs["Distortion"].default_value = 1.85
    wave.inputs["Detail"].default_value = 4.5
    wave.inputs["Detail Scale"].default_value = 1.4
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])

    # Soft luminous bands so dark lanes carve smoothly across glowing amber plasma
    streak = nt.nodes.new("ShaderNodeValToRGB")
    reset_color_ramp(streak.color_ramp, [
        (0.08, (0.28, 0.28, 0.28, 1.0)),
        (0.48, (0.68, 0.68, 0.68, 1.0)),
        (0.88, (1.0, 1.0, 1.0, 1.0)),
    ])
    streak.color_ramp.interpolation = "B_SPLINE"
    nt.links.new(wave.outputs["Fac"], streak.inputs["Fac"])

    # Radial envelope: sharp blazing inner ISCO, graceful fade to 0 at outer rim
    env = nt.nodes.new("ShaderNodeValToRGB")
    if is_arch:
        reset_color_ramp(env.color_ramp, [
            (0.0, (0.0, 0.0, 0.0, 1.0)),
            (0.06, (0.95, 0.95, 0.95, 1.0)),
            (0.32, (0.55, 0.55, 0.55, 1.0)),
            (0.75, (0.14, 0.14, 0.14, 1.0)),
            (1.0, (0.0, 0.0, 0.0, 1.0)),
        ])
    else:
        reset_color_ramp(env.color_ramp, [
            (0.0, (0.0, 0.0, 0.0, 1.0)),
            (0.05, (1.0, 1.0, 1.0, 1.0)),
            (0.28, (0.78, 0.78, 0.78, 1.0)),
            (0.68, (0.34, 0.34, 0.34, 1.0)),
            (1.0, (0.0, 0.0, 0.0, 1.0)),
        ])
    env.color_ramp.interpolation = "B_SPLINE"
    nt.links.new(mr.outputs["Result"], env.inputs["Fac"])

    alpha = nt.nodes.new("ShaderNodeMath")
    alpha.operation = "MULTIPLY"
    nt.links.new(streak.outputs["Color"], alpha.inputs[0])
    nt.links.new(env.outputs["Color"], alpha.inputs[1])

    # Keep razor-thin blazing inner photon edge solid
    col = nt.nodes.new("ShaderNodeValToRGB")
    if color_mode == "cyan_quasar":
        reset_color_ramp(col.color_ramp, [
            (0.02, (1.0, 1.0, 1.0, 1.0)),
            (0.18, hex_to_rgba("#3CE2FF")),
            (0.55, hex_to_rgba("#2B4CFF")),
            (0.92, hex_to_rgba("#220545")),
        ])
    else:
        reset_color_ramp(col.color_ramp, [
            (0.02, (1.0, 0.88, 0.56, 1.0)),
            (0.16, hex_to_rgba("#FFAA2B")),
            (0.45, hex_to_rgba("#E84208")),
            (0.84, hex_to_rgba("#4A0803")),
        ])
    nt.links.new(mr.outputs["Result"], col.inputs["Fac"])

    # Modulate emission strength by streak brightness for authentic volumetric plasma depth
    str_mult = nt.nodes.new("ShaderNodeMath")
    str_mult.operation = "MULTIPLY"
    str_mult.inputs[1].default_value = strength
    nt.links.new(alpha.outputs["Value"], str_mult.inputs[0])

    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(col.outputs["Color"], em.inputs["Color"])
    nt.links.new(str_mult.outputs["Value"], em.inputs["Strength"])

    mix_s = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(alpha.outputs["Value"], mix_s.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix_s.inputs[1])
    nt.links.new(em.outputs["Emission"], mix_s.inputs[2])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix_s.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_black_hole(name: str, loc=(0, 0, 0), radius: float = 1.25,
                     frame_end: int = 240, color_mode: str = "gargantua",
                     tilt_deg: tuple[float, float, float] = (8.0, -7.0, 0.0)) -> bpy.types.Object:
    """Interstellar-grade Gargantua 3D Black Hole: pitch-black void shadow, razor photon ring,
    swirling high-contrast annulus accretion disk & upper/lower bent-light arch."""
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(loc)
    root.rotation_euler = Euler([math.radians(a) for a in tilt_deg])

    # Pitch-black Event Horizon (pure zero emission, zero reflection!)
    eh = create_uv_sphere(f"{name}_EventHorizon", radius=radius, segments=72, rings=36, location=(0, 0, 0))
    eh.parent = root
    eh_mat = bpy.data.materials.new(f"{name}_EHMat")
    eh_mat.use_nodes = True
    nt = eh_mat.node_tree
    nt.nodes.clear()
    em_black = nt.nodes.new("ShaderNodeEmission")
    em_black.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    em_black.inputs["Strength"].default_value = 0.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em_black.outputs["Emission"], out.inputs["Surface"])
    eh.data.materials.append(eh_mat)

    # Razor-thin blazing white-gold Photon Ring
    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius * 1.04, minor_radius=radius * 0.022,
        major_segments=112, minor_segments=16, location=(0, 0, 0)
    )
    pring = bpy.context.active_object
    pring.name = f"{name}_PhotonRing"
    pring.parent = root
    set_smooth(pring)
    pmat = bpy.data.materials.new(f"{name}_PhotonMat")
    pmat.use_nodes = True
    pnt = pmat.node_tree
    pnt.nodes.clear()
    pem = pnt.nodes.new("ShaderNodeEmission")
    pem.inputs["Color"].default_value = (
        hex_to_rgba("#9EEFFF") if color_mode == "cyan_quasar" else (1.0, 0.82, 0.45, 1.0)
    )
    pem.inputs["Strength"].default_value = 5.5
    pout = pnt.nodes.new("ShaderNodeOutputMaterial")
    pnt.links.new(pem.outputs["Emission"], pout.inputs["Surface"])
    pring.data.materials.append(pmat)
    pring.visible_shadow = False

    # Swirling horizontal annulus accretion disk (true circular ring mesh!)
    outer_r = radius * 3.75
    inner_r = radius * 1.12
    disk_mat = _build_accretion_material(
        f"{name}_DiskMat", inner_r, outer_r, frame_end=frame_end, strength=4.2, color_mode=color_mode, is_arch=False
    )
    disk = create_annulus_mesh(f"{name}_Disk", inner_r=inner_r, outer_r=outer_r, segments=144, rings=8)
    disk.parent = root
    disk.data.materials.append(disk_mat)
    disk.visible_shadow = False

    # Gravitational-lensing vertical bent-light arch behind shadow (Interstellar silhouette!)
    arch_mat = _build_accretion_material(
        f"{name}_ArchMat", radius * 1.01, radius * 2.25,
        frame_end=frame_end, strength=3.4, color_mode=color_mode, is_arch=True,
    )
    arch = create_annulus_mesh(f"{name}_LensingArch", inner_r=radius * 1.01, outer_r=radius * 2.25, segments=128, rings=6)
    arch.parent = root
    arch.location = Vector((0.0, radius * 0.16, 0.0))
    arch.rotation_euler = Euler((math.radians(90.0), 0.0, 0.0))
    arch.data.materials.append(arch_mat)
    arch.visible_shadow = False

    # Orbiting glowing plasma embers (small crisp sparks)
    rng = random.Random(101)
    spark_mat = bpy.data.materials.new(f"{name}_SparkMat")
    spark_mat.use_nodes = True
    snt = spark_mat.node_tree
    snt.nodes.clear()
    sem = snt.nodes.new("ShaderNodeEmission")
    sem.inputs["Color"].default_value = (1.0, 0.65, 0.22, 1.0)
    sem.inputs["Strength"].default_value = 6.5
    snt.links.new(sem.outputs["Emission"], snt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])

    orbit_rig = bpy.data.objects.new(f"{name}_SparksRig", None)
    bpy.context.scene.collection.objects.link(orbit_rig)
    orbit_rig.parent = root
    for i in range(48):
        ang = rng.uniform(0.0, math.tau)
        dist = rng.uniform(radius * 1.4, radius * 3.55)
        zh = rng.uniform(-radius * 0.18, radius * 0.18)
        sz = rng.uniform(radius * 0.012, radius * 0.026)
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=1, radius=sz, location=(math.cos(ang) * dist, math.sin(ang) * dist, zh)
        )
        sp = bpy.context.active_object
        sp.name = f"{name}_Spark_{i}"
        sp.parent = orbit_rig
        sp.data.materials.append(spark_mat)
        sp.visible_shadow = False

    orbit_rig.rotation_euler = Euler((0, 0, 0))
    orbit_rig.keyframe_insert("rotation_euler", frame=1)
    orbit_rig.rotation_euler = Euler((0, 0, math.radians(240)))
    orbit_rig.keyframe_insert("rotation_euler", frame=frame_end)
    return root


def build_titanium_probe(name: str, loc=(0, 0, 0), scale: float = 1.0) -> bpy.types.Object:
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(loc)

    mat_ti = bpy.data.materials.new(f"{name}_TiMat")
    mat_ti.use_nodes = True
    bsdf_ti = mat_ti.node_tree.nodes["Principled BSDF"]
    bsdf_ti.inputs["Base Color"].default_value = (0.48, 0.52, 0.58, 1.0)
    set_socket(bsdf_ti, "Metallic", 0.94)
    set_socket(bsdf_ti, "Roughness", 0.24)

    mat_au = bpy.data.materials.new(f"{name}_GoldMat")
    mat_au.use_nodes = True
    bsdf_au = mat_au.node_tree.nodes["Principled BSDF"]
    bsdf_au.inputs["Base Color"].default_value = (0.95, 0.68, 0.18, 1.0)
    set_socket(bsdf_au, "Metallic", 0.98)
    set_socket(bsdf_au, "Roughness", 0.28)

    mat_glow = bpy.data.materials.new(f"{name}_GlowMat")
    mat_glow.use_nodes = True
    gnt = mat_glow.node_tree
    gnt.nodes.clear()
    gem = gnt.nodes.new("ShaderNodeEmission")
    gem.inputs["Color"].default_value = hex_to_rgba("#00E8FF")
    gem.inputs["Strength"].default_value = 4.8
    gnt.links.new(gem.outputs["Emission"], gnt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])

    bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=0.46 * scale, depth=1.15 * scale, location=(0, 0, 0))
    body = bpy.context.active_object
    body.parent = root
    set_smooth(body)
    body.data.materials.append(mat_ti)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=20, radius=0.46 * scale, location=(0, 0, 0.56 * scale))
    nose = bpy.context.active_object
    nose.scale = (1.0, 1.0, 0.65)
    nose.parent = root
    set_smooth(nose)
    nose.data.materials.append(mat_au)

    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.49 * scale, minor_radius=0.048 * scale,
        major_segments=56, minor_segments=14, location=(0, 0, -0.18 * scale)
    )
    collar = bpy.context.active_object
    collar.parent = root
    set_smooth(collar)
    collar.data.materials.append(mat_glow)

    bpy.ops.mesh.primitive_cone_add(
        vertices=32, radius1=0.38 * scale, radius2=0.22 * scale, depth=0.38 * scale,
        location=(0, 0, -0.72 * scale)
    )
    bell = bpy.context.active_object
    bell.parent = root
    set_smooth(bell)
    bell.data.materials.append(mat_ti)

    for i in range(4):
        ang = i * (math.pi / 2.0) + math.pi / 4.0
        bpy.ops.mesh.primitive_cube_add(
            size=1.0, location=(math.cos(ang) * 0.58 * scale, math.sin(ang) * 0.58 * scale, -0.45 * scale)
        )
        fin = bpy.context.active_object
        fin.scale = (0.34 * scale, 0.05 * scale, 0.42 * scale)
        fin.rotation_euler = Euler((0, 0, ang))
        fin.parent = root
        fin.data.materials.append(mat_ti)

    return root


def build_reflective_grid_floor(name: str = "StudioFloor", size: float = 240.0,
                                z: float = 0.0, grid_hex: str = "#1C9EFF") -> bpy.types.Object:
    """Dark obsidian mirror studio floor with subtle LARGE metric grid (zero moire!)."""
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, z))
    floor = bpy.context.active_object
    floor.name = name
    mat = bpy.data.materials.new(f"{name}_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    # Large crisp squares — zero moire stripes even at grazing camera angles!
    brick.inputs["Scale"].default_value = 0.35
    brick.inputs["Brick Width"].default_value = 1.0
    brick.inputs["Row Height"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = 0.012
    brick.inputs["Mortar Smooth"].default_value = 0.25
    brick.inputs["Color1"].default_value = (0.004, 0.006, 0.012, 1.0)
    brick.inputs["Color2"].default_value = (0.004, 0.006, 0.012, 1.0)
    brick.inputs["Mortar"].default_value = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])

    vlen = nt.nodes.new("ShaderNodeVectorMath")
    vlen.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], vlen.inputs[0])
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.inputs["From Min"].default_value = 14.0
    fade.inputs["From Max"].default_value = size * 0.38
    fade.inputs["To Min"].default_value = 0.55
    fade.inputs["To Max"].default_value = 0.0
    fade.clamp = True
    nt.links.new(vlen.outputs["Value"], fade.inputs["Value"])

    em_s = nt.nodes.new("ShaderNodeMath")
    em_s.operation = "MULTIPLY"
    nt.links.new(brick.outputs["Fac"], em_s.inputs[0])
    nt.links.new(fade.outputs["Result"], em_s.inputs[1])

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.005, 0.007, 0.014, 1.0)
    set_socket(bsdf, "Metallic", 0.65)
    set_socket(bsdf, "Roughness", 0.14)
    bsdf.inputs["Emission Color"].default_value = hex_to_rgba(grid_hex)
    nt.links.new(em_s.outputs["Value"], bsdf.inputs["Emission Strength"])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    floor.data.materials.append(mat)
    return floor


def build_celestial_by_style(style: str, name: str, loc=(0, 0, 0), radius: float = 1.0,
                             frame_end: int = 240) -> bpy.types.Object:
    s = str(style or "earth").strip().lower()
    if s == "earth":
        return build_earth(name, loc=loc, radius=radius)
    if s in {"jupiter", "saturn", "neptune", "crimson", "emerald"}:
        return build_gas_giant(name, loc=loc, radius=radius, palette=s, has_rings=(s == "saturn"))
    if s in {"lava", "molten", "venus", "magma"}:
        return build_lava_world(name, loc=loc, radius=radius)
    if s in {"ice", "europa", "enceladus", "frozen"}:
        return build_ice_world(name, loc=loc, radius=radius)
    if s in {"sun", "star", "yellow_star"}:
        return build_star(name, loc=loc, radius=radius, frame_end=frame_end)
    if s in {"hypergiant", "red_giant", "betelgeuse"}:
        return build_star(name, loc=loc, radius=radius, color_core="#FFCA66", color_mid="#D93608",
                          color_edge="#4A0401", strength=3.8, frame_end=frame_end)
    if s in {"blue_star", "pop3_star"}:
        return build_star(name, loc=loc, radius=radius, color_core="#F4FBFF", color_mid="#2EAFFF",
                          color_edge="#0B2CA6", strength=4.8, frame_end=frame_end)
    if s in {"neutron", "pulsar", "magnetar"}:
        return build_neutron_star(name, loc=loc, radius=radius, frame_end=frame_end)
    if s in {"black_hole", "gargantua", "quasar"}:
        mode = "cyan_quasar" if s == "quasar" else "gargantua"
        return build_black_hole(name, loc=loc, radius=radius, frame_end=frame_end, color_mode=mode)
    return build_gas_giant(name, loc=loc, radius=radius, palette="jupiter", has_rings=False)


# ==============================================================================
# 5 AAA Scene Directors
# ==============================================================================

def scene_scale_showdown(spec: dict[str, Any], frame_end: int) -> dict[str, Any]:
    build_space_world(nebula_a="#0A1E48", nebula_b="#2B0E42", nebula_strength=0.45, seed=11)
    build_reflective_grid_floor("StudioFloor", size=240.0, z=0.0, grid_hex="#1480FF")

    default_bodies = [
        {"name": "EARTH", "style": "earth", "radius": 0.72},
        {"name": "SATURN", "style": "saturn", "radius": 1.65},
        {"name": "THE SUN", "style": "sun", "radius": 3.45},
        {"name": "GARGANTUA", "style": "black_hole", "radius": 4.95},
    ]
    bodies = (spec.get("bodies") or default_bodies)[:5]

    placed: list[dict[str, Any]] = []
    for idx, b in enumerate(bodies):
        r = float(b.get("radius", [0.72, 1.55, 3.15, 4.9, 6.4][min(idx, 4)]))
        style = str(b.get("style", "earth")).lower()
        pad_factor = 3.25 if style in {"black_hole", "gargantua", "quasar"} else (2.45 if style == "saturn" else 1.55)
        if idx == 0:
            x_pos = 0.0
        else:
            prev_r = placed[-1]["radius"]
            prev_pad = placed[-1]["pad"]
            x_pos = placed[-1]["x"] + prev_r * prev_pad + r * pad_factor * 0.78 + 1.4
        z_pos = r + (1.55 if style in {"black_hole", "gargantua", "quasar"} else 0.14)
        obj = build_celestial_by_style(style, f"Body_{idx}_{b.get('name', style)}",
                                       loc=(x_pos, 0.0, z_pos), radius=r, frame_end=frame_end)
        if style not in {"black_hole", "gargantua", "quasar"}:
            obj.rotation_euler = Euler((0, 0, 0))
            obj.keyframe_insert("rotation_euler", frame=1)
            obj.rotation_euler = Euler((0, 0, math.radians(70 if idx % 2 == 0 else -55)))
            obj.keyframe_insert("rotation_euler", frame=frame_end)
        placed.append({"x": x_pos, "z": z_pos, "radius": r, "pad": pad_factor, "name": b.get("name", style)})

    last = placed[-1]
    if str(bodies[-1].get("style", "")).lower() != "earth":
        tiny_earth = build_earth("Earth_Ref", loc=(last["x"] - last["radius"] * 1.65, -last["radius"] * 0.85, 0.42), radius=0.38)
        tiny_earth.rotation_euler = Euler((0, 0, 0))
        tiny_earth.keyframe_insert("rotation_euler", frame=1)
        tiny_earth.rotation_euler = Euler((0, 0, math.radians(180)))
        tiny_earth.keyframe_insert("rotation_euler", frame=frame_end)

    # Dramatic side crescent key light + subtle cool rim
    add_key_light("KeySun", energy=5.2, color=(1.0, 0.94, 0.86), location=(-28, -12, 18), target=(last["x"] * 0.5, 0, 2.0))
    add_key_light("RimLight", energy=1.35, color=(0.35, 0.68, 1.0), location=(last["x"] + 25, 22, 18), target=(last["x"] * 0.5, 0, 2.0))

    aspect = spec.get("width", 1080) / max(1, spec.get("height", 1920))
    is_vert = aspect < 1.0
    cam = create_camera("MainCam", lens=(28.0 if is_vert else 32.0))
    tgt = get_cam_target(cam)

    thumb_angle = spec.get("thumb_angle")
    if spec.get("render_mode") == "still" and thumb_angle:
        if thumb_angle == "low_epic":
            cam.location = Vector((last["x"] - last["radius"] * 2.2, -last["radius"] * 3.8, 1.4))
            tgt.location = Vector((last["x"], 0.0, last["z"] * 1.02))
        elif thumb_angle == "close_dramatic":
            cam.location = Vector((last["x"] + last["radius"] * 1.2, -last["radius"] * 4.2, last["z"] * 1.22))
            tgt.location = Vector((last["x"], 0.0, last["z"]))
        else:
            cam.location = Vector((placed[0]["x"] - 1.8, -(last["x"] * 0.68 + 8.5), last["radius"] * 0.95 + 2.8))
            tgt.location = Vector((last["x"] * 0.60, 0.0, last["z"] * 0.72))
    else:
        n = len(placed)
        for i, p in enumerate(placed):
            frac = i / max(1, n - 1)
            f = max(1, int(round(1 + frac * (frame_end - 1))))
            dist = p["radius"] * (5.6 if is_vert else 3.8) + 2.8
            cam.location = Vector((p["x"] - p["radius"] * 0.75, -dist, p["radius"] * 0.70 + 1.1))
            cam.keyframe_insert("location", frame=f)
            tgt.location = Vector((p["x"], 0.0, p["z"] * 0.94))
            tgt.keyframe_insert("location", frame=f)
        set_bezier_interpolation(cam)
        set_bezier_interpolation(tgt)

    return {"events": [{"time_frac": i / max(1, len(placed)), "type": "whoosh", "intensity": 0.65} for i in range(len(placed))]}


def scene_blackhole_dive(spec: dict[str, Any], frame_end: int) -> dict[str, Any]:
    build_space_world(nebula_a="#0E1436", nebula_b="#2C0D0A", nebula_strength=0.40, star_scale=250.0, seed=23)
    color_mode = spec.get("color_mode", "gargantua")
    build_black_hole("Gargantua", loc=(0, 0, 0), radius=1.45, frame_end=frame_end,
                     color_mode=color_mode, tilt_deg=(11.0, -8.0, 0.0))

    star = build_star("DoomedStar", loc=(-5.8, 1.8, 0.9), radius=0.42,
                      color_core="#FFFFFF", color_mid="#3DC8FF", color_edge="#0D34A6",
                      strength=5.0, frame_end=frame_end)
    star.keyframe_insert("location", frame=1)
    star.location = Vector((-2.9, -2.0, 0.25))
    star.keyframe_insert("location", frame=int(frame_end * 0.55))
    star.location = Vector((-1.5, -0.6, 0.05))
    star.keyframe_insert("location", frame=frame_end)
    star.scale = Vector((1.0, 1.0, 1.0))
    star.keyframe_insert("scale", frame=1)
    star.scale = Vector((1.18, 0.86, 0.86))
    star.keyframe_insert("scale", frame=int(frame_end * 0.65))
    star.scale = Vector((0.35, 0.22, 0.22))
    star.keyframe_insert("scale", frame=frame_end)
    set_bezier_interpolation(star)

    aspect = spec.get("width", 1080) / max(1, spec.get("height", 1920))
    is_vert = aspect < 1.0
    cam = create_camera("MainCam", lens=(26.0 if is_vert else 30.0))
    tgt = get_cam_target(cam)

    thumb_angle = spec.get("thumb_angle")
    if spec.get("render_mode") == "still" and thumb_angle:
        if thumb_angle == "close_dramatic":
            cam.location = Vector((2.6, -7.8, 1.45))
            tgt.location = Vector((0.0, 0.0, 0.0))
        elif thumb_angle == "low_epic":
            cam.location = Vector((-4.2, -9.2, -0.75))
            tgt.location = Vector((0.0, 0.0, 0.15))
        else:
            cam.location = Vector((-4.8, -10.8, 2.2))
            tgt.location = Vector((-0.4, 0.0, 0.0))
    else:
        waypoints = [
            (1, (-4.5 if is_vert else -5.5, -13.5 if is_vert else -10.8, 3.0), (0.0, 0.0, 0.0)),
            (int(frame_end * 0.48), (1.8, -10.2 if is_vert else -7.8, 1.1), (0.0, 0.0, 0.0)),
            (int(frame_end * 0.78), (3.8, -7.6 if is_vert else -5.8, -0.35), (0.0, 0.0, 0.05)),
            (frame_end, (1.2, -6.2, 0.65), (0.0, 0.0, 0.0)),
        ]
        for f, loc, tloc in waypoints:
            cam.location = Vector(loc)
            cam.keyframe_insert("location", frame=max(1, f))
            tgt.location = Vector(tloc)
            tgt.keyframe_insert("location", frame=max(1, f))
        set_bezier_interpolation(cam)
        set_bezier_interpolation(tgt)

    return {
        "events": [
            {"time_frac": 0.05, "type": "impact", "intensity": 0.85},
            {"time_frac": 0.55, "type": "whoosh", "intensity": 0.7},
            {"time_frac": 0.88, "type": "impact", "intensity": 0.9},
        ]
    }


def scene_gravity_crush(spec: dict[str, Any], frame_end: int) -> dict[str, Any]:
    build_space_world(nebula_a="#071C3A", nebula_b="#24081E", nebula_strength=0.38, seed=37)
    build_reflective_grid_floor("TestFloor", size=80.0, z=0.0, grid_hex="#00C8FF")

    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=2.3, depth=0.38, location=(0, 0, 0.19))
    pad = bpy.context.active_object
    pad.name = "ImpactPad"
    set_smooth(pad)
    pmat = bpy.data.materials.new("PadMat")
    pmat.use_nodes = True
    bsdf = pmat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.04, 0.05, 0.07, 1.0)
    set_socket(bsdf, "Metallic", 0.92)
    set_socket(bsdf, "Roughness", 0.22)
    pad.data.materials.append(pmat)

    bpy.ops.mesh.primitive_torus_add(major_radius=2.35, minor_radius=0.055, major_segments=64, minor_segments=12, location=(0, 0, 0.36))
    cring = bpy.context.active_object
    set_smooth(cring)
    rmat = bpy.data.materials.new("RingWarnMat")
    rmat.use_nodes = True
    rnt = rmat.node_tree
    rnt.nodes.clear()
    rem = rnt.nodes.new("ShaderNodeEmission")
    rem.inputs["Color"].default_value = hex_to_rgba("#FFB800")
    rem.inputs["Strength"].default_value = 3.8
    rnt.links.new(rem.outputs["Emission"], rnt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    cring.data.materials.append(rmat)

    for sx in (-3.2, 3.2):
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.14, depth=14.0, location=(sx, 2.8, 7.0))
        pil = bpy.context.active_object
        pil.data.materials.append(pmat)
        for hz in range(2, 13, 2):
            bpy.ops.mesh.primitive_torus_add(major_radius=0.19, minor_radius=0.025, location=(sx, 2.8, hz))
            band = bpy.context.active_object
            band.data.materials.append(rmat)

    probe = build_titanium_probe("TestProbe", loc=(0, 0, 7.8), scale=1.05)
    impact_f = int(frame_end * 0.62)

    probe.location = Vector((0, 0, 7.6))
    probe.keyframe_insert("location", frame=1)
    probe.location = Vector((0, 0, 6.9))
    probe.keyframe_insert("location", frame=int(frame_end * 0.25))
    probe.location = Vector((0, 0, 0.92))
    probe.keyframe_insert("location", frame=impact_f)
    probe.location = Vector((0, 0, 0.48))
    probe.keyframe_insert("location", frame=min(frame_end, impact_f + 4))
    probe.keyframe_insert("location", frame=frame_end)

    probe.scale = Vector((1.0, 1.0, 1.0))
    probe.keyframe_insert("scale", frame=1)
    probe.keyframe_insert("scale", frame=impact_f)
    probe.scale = Vector((1.95, 1.95, 0.14))
    probe.keyframe_insert("scale", frame=min(frame_end, impact_f + 4))
    probe.keyframe_insert("scale", frame=frame_end)

    bpy.ops.mesh.primitive_torus_add(major_radius=1.0, minor_radius=0.055, major_segments=72, minor_segments=14, location=(0, 0, 0.52))
    sw = bpy.context.active_object
    sw.name = "Shockwave"
    set_smooth(sw)
    sw_mat = bpy.data.materials.new("ShockwaveMat")
    sw_mat.use_nodes = True
    swnt = sw_mat.node_tree
    swnt.nodes.clear()
    swem = swnt.nodes.new("ShaderNodeEmission")
    swem.inputs["Color"].default_value = hex_to_rgba("#00E8FF")
    swem.inputs["Strength"].default_value = 6.2
    swnt.links.new(swem.outputs["Emission"], swnt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    sw.data.materials.append(sw_mat)
    sw.scale = Vector((0.01, 0.01, 0.01))
    sw.keyframe_insert("scale", frame=max(1, impact_f - 1))
    sw.scale = Vector((5.8, 5.8, 0.85))
    sw.keyframe_insert("scale", frame=min(frame_end, impact_f + 22))
    sw.scale = Vector((9.2, 9.2, 0.05))
    sw.keyframe_insert("scale", frame=frame_end)

    rng = random.Random(55)
    deb_mat = bpy.data.materials.new("DebrisMat")
    deb_mat.use_nodes = True
    dnt = deb_mat.node_tree
    dnt.nodes.clear()
    dem = dnt.nodes.new("ShaderNodeEmission")
    dem.inputs["Color"].default_value = hex_to_rgba("#FF6A1A")
    dem.inputs["Strength"].default_value = 8.5
    dnt.links.new(dem.outputs["Emission"], dnt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    for i in range(30):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=rng.uniform(0.04, 0.11), location=(0, 0, 0.55))
        d = bpy.context.active_object
        d.data.materials.append(deb_mat)
        d.scale = Vector((0.01, 0.01, 0.01))
        d.keyframe_insert("scale", frame=max(1, impact_f - 1))
        d.keyframe_insert("location", frame=max(1, impact_f - 1))
        ang = rng.uniform(0.0, math.tau)
        spd = rng.uniform(2.2, 6.2)
        h_peak = rng.uniform(0.8, 4.2)
        d.scale = Vector((1.0, 1.0, 1.0))
        d.keyframe_insert("scale", frame=impact_f)
        d.location = Vector((math.cos(ang) * spd, math.sin(ang) * spd, h_peak))
        d.keyframe_insert("location", frame=min(frame_end, impact_f + 28))
        d.scale = Vector((0.25, 0.25, 0.25))
        d.keyframe_insert("scale", frame=frame_end)

    add_key_light("SpotTop", energy=1150.0, color=(0.92, 0.96, 1.0), location=(0, -3.5, 11.5), target=(0, 0, 1.5), light_type="AREA", size=3.5)
    add_key_light("WarmRim", energy=850.0, color=(1.0, 0.56, 0.20), location=(6.5, 4.0, 5.0), target=(0, 0, 1.2), light_type="AREA", size=2.5)
    add_key_light("CyanRim", energy=750.0, color=(0.18, 0.85, 1.0), location=(-6.5, -2.5, 4.0), target=(0, 0, 1.2), light_type="AREA", size=2.5)

    aspect = spec.get("width", 1080) / max(1, spec.get("height", 1920))
    is_vert = aspect < 1.0
    cam = create_camera("MainCam", lens=(28.0 if is_vert else 32.0))
    tgt = get_cam_target(cam)

    if spec.get("render_mode") == "still":
        cam.location = Vector((4.8, -8.5, 3.2))
        tgt.location = Vector((0.0, 0.0, 2.2))
    else:
        cam.location = Vector((3.8, -9.8 if is_vert else -8.2, 4.8))
        cam.keyframe_insert("location", frame=1)
        tgt.location = Vector((0.0, 0.0, 5.8))
        tgt.keyframe_insert("location", frame=1)

        cam.location = Vector((2.6, -7.8 if is_vert else -6.4, 2.2))
        cam.keyframe_insert("location", frame=impact_f)
        tgt.location = Vector((0.0, 0.0, 0.95))
        tgt.keyframe_insert("location", frame=impact_f)

        cam.location = Vector((2.85, -7.5, 2.65))
        cam.keyframe_insert("location", frame=min(frame_end, impact_f + 3))
        cam.location = Vector((2.35, -7.9, 1.95))
        cam.keyframe_insert("location", frame=min(frame_end, impact_f + 7))

        cam.location = Vector((-1.8, -7.6, 2.0))
        cam.keyframe_insert("location", frame=frame_end)
        tgt.location = Vector((0.0, 0.0, 0.75))
        tgt.keyframe_insert("location", frame=frame_end)

    return {
        "events": [
            {"time_frac": 0.05, "type": "tick", "intensity": 0.55},
            {"time_frac": 0.35, "type": "whoosh", "intensity": 0.7},
            {"time_frac": 0.62, "type": "impact", "intensity": 1.0},
        ]
    }


def scene_exoplanet_flyby(spec: dict[str, Any], frame_end: int) -> dict[str, Any]:
    style = spec.get("planet_style", "lava")
    if style in {"lava", "molten"}:
        neb_a, neb_b = "#320E08", "#100820"
    elif style in {"ice", "europa"}:
        neb_a, neb_b = "#092647", "#0C1130"
    else:
        neb_a, neb_b = "#16204A", "#2C1038"

    build_space_world(nebula_a=neb_a, nebula_b=neb_b, nebula_strength=0.45, seed=64)

    planet = build_celestial_by_style(style, "HeroExoplanet", loc=(0, 0, 0), radius=2.6, frame_end=frame_end)
    planet.rotation_euler = Euler((math.radians(8), 0, 0))
    planet.keyframe_insert("rotation_euler", frame=1)
    planet.rotation_euler = Euler((math.radians(8), 0, math.radians(32)))
    planet.keyframe_insert("rotation_euler", frame=frame_end)

    build_star("HostStar", loc=(4.6, 6.2, 2.1), radius=1.15,
               color_core="#FFF4C2", color_mid="#FF9624", color_edge="#B82B06",
               strength=7.2, frame_end=frame_end)

    # Smooth-shaded irregular displaced asteroids
    rng = random.Random(77)
    rock_mat = bpy.data.materials.new("AsteroidMat")
    rock_mat.use_nodes = True
    bsdf = rock_mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.12, 0.10, 0.09, 1.0)
    set_socket(bsdf, "Roughness", 0.90)
    for i in range(16):
        pos = (rng.uniform(-4.6, 4.6), rng.uniform(-7.2, -3.8), rng.uniform(-2.8, 3.0))
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=rng.uniform(0.05, 0.18), location=pos)
        ast = bpy.context.active_object
        set_smooth(ast)
        ast.scale = (rng.uniform(0.7, 1.4), rng.uniform(0.7, 1.3), rng.uniform(0.6, 1.2))
        ast.data.materials.append(rock_mat)
        ast.rotation_euler = Euler((rng.uniform(0, 6), rng.uniform(0, 6), 0))
        ast.keyframe_insert("rotation_euler", frame=1)
        ast.rotation_euler = Euler((rng.uniform(0, 6) + 1.8, rng.uniform(0, 6) + 1.4, 0.8))
        ast.keyframe_insert("rotation_euler", frame=frame_end)

    # Dramatic crescent terminator lighting from host star side!
    add_key_light("HostSunLight", energy=6.5, color=(1.0, 0.82, 0.60), location=(9.0, 6.0, 3.5), target=(0, 0, 0))
    add_key_light("SpaceFill", energy=0.35, color=(0.35, 0.58, 1.0), location=(-9.0, -7.0, 2.0), target=(0, 0, 0))

    aspect = spec.get("width", 1080) / max(1, spec.get("height", 1920))
    is_vert = aspect < 1.0
    cam = create_camera("MainCam", lens=(28.0 if is_vert else 32.0))
    tgt = get_cam_target(cam)

    if spec.get("render_mode") == "still":
        cam.location = Vector((-4.2, -8.8, 1.1))
        tgt.location = Vector((0.6, 0.0, 0.25))
    else:
        cam.location = Vector((-5.6, -11.2 if is_vert else -8.8, 1.8))
        cam.keyframe_insert("location", frame=1)
        tgt.location = Vector((0.4, 0.0, 0.2))
        tgt.keyframe_insert("location", frame=1)
        cam.location = Vector((-1.4, -8.4 if is_vert else -6.4, -0.4))
        cam.keyframe_insert("location", frame=frame_end)
        tgt.location = Vector((1.1, 0.2, 0.45))
        tgt.keyframe_insert("location", frame=frame_end)
        set_bezier_interpolation(cam)
        set_bezier_interpolation(tgt)

    return {"events": [{"time_frac": 0.1, "type": "whoosh", "intensity": 0.6}, {"time_frac": 0.65, "type": "tick", "intensity": 0.45}]}


def scene_cosmic_collision(spec: dict[str, Any], frame_end: int) -> dict[str, Any]:
    build_space_world(nebula_a="#200E3A", nebula_b="#421210", nebula_strength=0.44, seed=91)

    left_style = spec.get("left_style", "earth")
    right_style = spec.get("right_style", "neutron")
    impact_f = int(frame_end * 0.68)

    body_a = build_celestial_by_style(left_style, "BodyA", loc=(-4.4, 0, 0), radius=1.35, frame_end=frame_end)
    body_b = build_celestial_by_style(right_style, "BodyB", loc=(4.4, 0, 0), radius=0.88 if right_style == "neutron" else 1.45, frame_end=frame_end)

    body_a.location = Vector((-4.2, 0.0, 0.0))
    body_a.keyframe_insert("location", frame=1)
    body_a.location = Vector((-0.65, 0.0, 0.0))
    body_a.keyframe_insert("location", frame=impact_f)
    body_a.location = Vector((-0.1, 0.0, 0.0))
    body_a.keyframe_insert("location", frame=frame_end)

    body_b.location = Vector((4.2, 0.0, 0.0))
    body_b.keyframe_insert("location", frame=1)
    body_b.location = Vector((0.65, 0.0, 0.0))
    body_b.keyframe_insert("location", frame=impact_f)
    body_b.location = Vector((0.1, 0.0, 0.0))
    body_b.keyframe_insert("location", frame=frame_end)

    # Crisp thin fiery shockwave ring (NEVER opaque white donut covering screen!)
    bpy.ops.mesh.primitive_torus_add(major_radius=1.0, minor_radius=0.055, major_segments=80, minor_segments=16, location=(0, 0, 0))
    sw = bpy.context.active_object
    sw.rotation_euler = Euler((math.radians(74), math.radians(12), 0))
    set_smooth(sw)
    sw_mat = bpy.data.materials.new("CollisionWaveMat")
    sw_mat.use_nodes = True
    swnt = sw_mat.node_tree
    swnt.nodes.clear()
    swem = swnt.nodes.new("ShaderNodeEmission")
    swem.inputs["Color"].default_value = hex_to_rgba("#FF9A28")
    swem.inputs["Strength"].default_value = 6.8
    swnt.links.new(swem.outputs["Emission"], swnt.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    sw.data.materials.append(sw_mat)
    sw.scale = Vector((0.01, 0.01, 0.01))
    sw.keyframe_insert("scale", frame=max(1, impact_f - 1))
    sw.scale = Vector((5.8, 5.8, 1.0))
    sw.keyframe_insert("scale", frame=frame_end)

    rng = random.Random(123)
    emat = bpy.data.materials.new("EjectaMat")
    emat.use_nodes = True
    ent = emat.node_tree
    ent.nodes.clear()
    eem = ent.nodes.new("ShaderNodeEmission")
    eem.inputs["Color"].default_value = hex_to_rgba("#FF7018")
    eem.inputs["Strength"].default_value = 7.5
    ent.links.new(eem.outputs["Emission"], ent.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    for i in range(48):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=rng.uniform(0.04, 0.12), location=(0, 0, 0))
        sp = bpy.context.active_object
        sp.data.materials.append(emat)
        sp.scale = Vector((0.01, 0.01, 0.01))
        sp.keyframe_insert("scale", frame=max(1, impact_f - 2))
        sp.keyframe_insert("location", frame=max(1, impact_f - 2))
        vec = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))).normalized()
        dist = rng.uniform(2.5, 6.8)
        sp.scale = Vector((1.0, 1.0, 1.0))
        sp.keyframe_insert("scale", frame=impact_f)
        sp.location = vec * dist
        sp.keyframe_insert("location", frame=frame_end)
        sp.scale = Vector((0.18, 0.18, 0.18))
        sp.keyframe_insert("scale", frame=frame_end)

    add_key_light("Key", energy=4.8, color=(1.0, 0.92, 0.85), location=(-12, -8, 6), target=(0, 0, 0))
    add_key_light("Rim", energy=2.0, color=(0.35, 0.78, 1.0), location=(8, 9, 5), target=(0, 0, 0))

    aspect = spec.get("width", 1080) / max(1, spec.get("height", 1920))
    is_vert = aspect < 1.0
    cam = create_camera("MainCam", lens=(26.0 if is_vert else 30.0))
    tgt = get_cam_target(cam)

    if spec.get("render_mode") == "still":
        cam.location = Vector((-1.4, -11.8 if is_vert else -9.0, 2.2))
        tgt.location = Vector((0.0, 0.0, 0.0))
    else:
        cam.location = Vector((-2.4, -14.2 if is_vert else -10.2, 2.8))
        cam.keyframe_insert("location", frame=1)
        cam.location = Vector((1.2, -10.8 if is_vert else -7.6, 1.2))
        cam.keyframe_insert("location", frame=impact_f)
        cam.location = Vector((2.6, -12.6 if is_vert else -9.4, 2.1))
        cam.keyframe_insert("location", frame=frame_end)
        tgt.location = Vector((0.0, 0.0, 0.0))
        set_bezier_interpolation(cam)

    return {
        "events": [
            {"time_frac": 0.15, "type": "whoosh", "intensity": 0.65},
            {"time_frac": 0.68, "type": "impact", "intensity": 1.0},
        ]
    }


SCENES = {
    "scale_showdown": scene_scale_showdown,
    "blackhole_dive": scene_blackhole_dive,
    "gravity_crush": scene_gravity_crush,
    "exoplanet_flyby": scene_exoplanet_flyby,
    "cosmic_collision": scene_cosmic_collision,
}


def main() -> None:
    argv = sys.argv
    if "--" not in argv:
        raise ValueError("Missing '-- <spec_json_path>' argument.")
    spec_path = Path(argv[argv.index("--") + 1])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    clear_scene()
    configure_render_and_compositor(spec)

    scene_type = str(spec.get("scene_type", "scale_showdown")).strip().lower()
    builder = SCENES.get(scene_type, scene_scale_showdown)

    scene = bpy.context.scene
    render_mode = spec.get("render_mode", "frames")
    fps = int(spec.get("fps", 24))
    duration = float(spec.get("duration", 6.0))
    frame_end = max(2, int(round(duration * fps)))
    scene.frame_start = 1
    scene.frame_end = frame_end

    meta = builder(spec, frame_end)

    out_dir = Path(spec.get("output_dir", "."))
    out_dir.mkdir(parents=True, exist_ok=True)

    if render_mode == "still":
        still_frame = int(spec.get("still_frame", max(1, int(frame_end * 0.55))))
        scene.frame_set(min(frame_end, max(1, still_frame)))
        out_path = Path(spec.get("output_path", out_dir / "still.png"))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(out_path.resolve())
        bpy.ops.render.render(write_still=True)
        print(f"[BLENDER] Rendered still -> {out_path}")
    elif spec.get("preview_frames"):
        for raw_f in spec["preview_frames"]:
            f = min(frame_end, max(1, int(raw_f)))
            scene.frame_set(f)
            out_path = out_dir / f"frame_{f:04d}.png"
            scene.render.filepath = str(out_path.resolve())
            bpy.ops.render.render(write_still=True)
            print(f"[BLENDER] Rendered preview frame {f}/{frame_end} -> {out_path}")
    else:
        frame_step = max(1, int(spec.get("frame_step", 1)))
        scene.frame_step = frame_step
        scene.render.filepath = str((out_dir / "frame_").resolve())
        bpy.ops.render.render(animation=True)
        print(f"[BLENDER] Rendered sequence ({frame_end} frames, step={frame_step}) -> {out_dir}")

    meta_path = spec.get("meta_output")
    if meta_path:
        Path(meta_path).write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
