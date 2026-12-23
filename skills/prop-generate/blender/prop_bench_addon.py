"""
Prop Lookdev & PBR Channel Inspector Add-on (Blender 4.x / 5.x)
Installable via Edit -> Preferences -> Add-ons -> Install from Disk, or embedded
inside prop_test_bench.blend (Text datablock with Register enabled).

Adds a 'Prop Bench' tab in the 3D Viewport Sidebar (press N):
  - 1-click inspection modes: Beauty (Full PBR), Albedo, Roughness, Metallic, AO, Normal Map
  - Eye-icon Live Map Toggles beside each channel (Albedo, AO, Roughness, Metallic, Normal)
  - Live PBR Material Controls (Roughness Contrast/Min/Max, Albedo Brightness/Saturation, Normal, AO, Metallic)
  - 1-click 'Load New GLB Prop' button (auto-centers, grounds at Z=0, normalizes to 1m, wires PBR inspector)
  - 1-click 'Render All 6 Channels' button
"""

bl_info = {
    "name": "Prop Lookdev & PBR Bench",
    "author": "Garage Prop Pipeline",
    "version": (1, 2, 0),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar (N) > Prop Bench",
    "description": "1-click PBR channel inspector, live eye-icon map toggles, PBR tuning sliders, and GLB batch pass renderer",
    "category": "3D View",
}

import os
import bpy
from bpy_extras.io_utils import ImportHelper
from mathutils import Vector

PROP_COLLECTION = "Test_Prop"
MODES = [
    ("BEAUTY",    "Full PBR (Beauty)", "Full Principled BSDF with studio lighting"),
    ("ALBEDO",    "Albedo Only",       "Unlit BaseColor texture"),
    ("ROUGHNESS", "Roughness Only",    "Unlit Roughness (black=mirror glossy, white=matte)"),
    ("METALLIC",  "Metallic Only",     "Unlit Metallic (black=dielectric, white=metal)"),
    ("AO",        "AO Only",           "Unlit Ambient Occlusion (black=crevice, white=open)"),
    ("NORMAL",    "Normal Map Only",   "Unlit Tangent-Space Normal Map"),
]

TOGGLE_ALBEDO = "PBR_TOGGLE_ALBEDO"
TOGGLE_AO = "PBR_TOGGLE_AO"
TOGGLE_ROUGHNESS = "PBR_TOGGLE_ROUGHNESS"
TOGGLE_METALLIC = "PBR_TOGGLE_METALLIC"
TUNE_ALBEDO = "PBR_TUNE_ALBEDO"
TUNE_ROUGHNESS = "PBR_TUNE_ROUGHNESS"
TUNE_METALLIC = "PBR_TUNE_METALLIC"


def _find_upstream_image_socket(sock, channel_hint=None):
    """Trace upstream from a BSDF input socket (past any PBR_TOGGLE_*, PBR_TUNE_*, or NORMAL_MAP nodes) to find the raw texture/channel socket."""
    visited = set()
    cur = sock
    while cur and cur.is_linked:
        link = cur.links[0]
        from_node = link.from_node
        from_sock = link.from_socket
        if from_node in visited:
            break
        visited.add(from_node)

        if from_node.type == "NORMAL_MAP":
            cur = from_node.inputs.get("Color")
            continue

        # Trace past our own non-destructive toggle & tune nodes
        if from_node.name == TOGGLE_AO:
            if channel_hint == "AO":
                b_in = _get_mix_input(from_node, "B")
                return b_in.links[0].from_socket if (b_in and b_in.is_linked) else None
            cur = _get_mix_input(from_node, "A")
            continue

        if from_node.name in (TOGGLE_ALBEDO, TOGGLE_ROUGHNESS, TOGGLE_METALLIC):
            cur = _get_mix_input(from_node, "B")
            continue

        if from_node.name == TUNE_ALBEDO:
            cur = from_node.inputs.get("Color")
            continue

        if from_node.name == TUNE_ROUGHNESS:
            cur = from_node.inputs.get("Value")
            continue

        if from_node.name == TUNE_METALLIC:
            cur = from_node.inputs[0]
            continue

        return from_sock
    return None


def _get_mix_input(mix_node, slot_name):
    """Get the active A or B input socket on a Blender 4.x/5.x ShaderNodeMix matching its data_type."""
    want_type = "RGBA" if mix_node.data_type == "RGBA" else "VALUE"
    for inp in mix_node.inputs:
        if inp.name == slot_name and inp.type == want_type:
            return inp
    # Fallback by name
    return mix_node.inputs.get(slot_name)


def _find_normal_map_node(bsdf):
    n_in = bsdf.inputs.get("Normal")
    if n_in and n_in.is_linked and n_in.links[0].from_node.type == "NORMAL_MAP":
        return n_in.links[0].from_node
    return None


def ensure_pbr_inspector_nodes(mat):
    """
    Non-destructively inspect a glTF-imported material, insert live PBR_TOGGLE_* nodes
    for Albedo, AO, Roughness, Metallic (and track NormalMap strength), and attach an
    Emission preview node for unlit channel inspection.
    """
    if not mat or not mat.use_nodes or not mat.node_tree:
        return None
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links

    out_node = next((n for n in nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    if not out_node:
        out_node = next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)
    bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not out_node or not bsdf:
        return None

    # Find or create dedicated Inspector Emission node
    em = nodes.get("PBR_INSPECT_EMISSION")
    if not em:
        em = nodes.new("ShaderNodeEmission")
        em.name = "PBR_INSPECT_EMISSION"
        em.label = "PBR Inspector Preview"
        em.location = (out_node.location.x - 220, out_node.location.y - 260)
        em.inputs["Strength"].default_value = 1.0

    # Locate raw sockets for each channel (tracing past any existing toggle nodes)
    sockets = {
        "BSDF": bsdf.outputs.get("BSDF"),
        "ALBEDO": _find_upstream_image_socket(bsdf.inputs.get("Base Color"), "ALBEDO"),
        "ROUGHNESS": _find_upstream_image_socket(bsdf.inputs.get("Roughness"), "ROUGHNESS"),
        "METALLIC": _find_upstream_image_socket(bsdf.inputs.get("Metallic"), "METALLIC"),
        "NORMAL": _find_upstream_image_socket(bsdf.inputs.get("Normal"), "NORMAL"),
        "AO": None,
    }

    # Find AO socket: glTF importer wires SeparateColor.Red -> glTF Material Output.Occlusion!
    for n in nodes:
        if n.type == "GROUP" and n.node_tree and "gltf" in n.node_tree.name.lower():
            occ_in = n.inputs.get("Occlusion")
            if occ_in and occ_in.is_linked:
                sockets["AO"] = occ_in.links[0].from_socket
                break

    # Fallback AO detection: if Roughness comes from a SeparateColor/SeparateRGB node, its Red output is glTF AO!
    if not sockets["AO"] and sockets["ROUGHNESS"]:
        sep_node = sockets["ROUGHNESS"].node
        if sep_node.type in ("SEPARATE_COLOR", "SEPRGB"):
            sockets["AO"] = sep_node.outputs[0]

    # Secondary fallback: if PBR_TOGGLE_AO already exists and has a non-Albedo B input
    if not sockets["AO"]:
        existing_ao = nodes.get(TOGGLE_AO)
        if existing_ao:
            b_in = _get_mix_input(existing_ao, "B")
            if b_in and b_in.is_linked and b_in.links[0].from_socket != sockets["ALBEDO"]:
                sockets["AO"] = b_in.links[0].from_socket

    # --- Insert non-destructive Live Tune + Toggle nodes once per material ---
    # 1. Albedo Tune (Hue/Sat/Val) + Toggle (A = neutral mid-grey clay, B = Tuned Albedo)
    tune_alb = nodes.get(TUNE_ALBEDO)
    if not tune_alb and sockets["ALBEDO"]:
        tune_alb = nodes.new("ShaderNodeHueSaturation")
        tune_alb.name = TUNE_ALBEDO
        tune_alb.label = "Tune Albedo (Sat/Bright)"
        tune_alb.location = (bsdf.location.x - 560, bsdf.location.y + 180)
        links.new(sockets["ALBEDO"], tune_alb.inputs["Color"])

    t_alb = nodes.get(TOGGLE_ALBEDO)
    if not t_alb and sockets["ALBEDO"]:
        t_alb = nodes.new("ShaderNodeMix")
        t_alb.name = TOGGLE_ALBEDO
        t_alb.label = "Toggle Albedo"
        t_alb.data_type = "RGBA"
        t_alb.blend_type = "MIX"
        t_alb.location = (bsdf.location.x - 360, bsdf.location.y + 180)
        t_alb.inputs["Factor"].default_value = 1.0
        _get_mix_input(t_alb, "A").default_value = (0.5, 0.5, 0.5, 1.0)
        links.new(tune_alb.outputs["Color"] if tune_alb else sockets["ALBEDO"], _get_mix_input(t_alb, "B"))
    elif t_alb and tune_alb:
        b_in = _get_mix_input(t_alb, "B")
        if b_in and (not b_in.is_linked or b_in.links[0].from_node != tune_alb):
            for lk in list(b_in.links):
                links.remove(lk)
            links.new(tune_alb.outputs["Color"], b_in)

    # 2. AO Toggle (Multiply AO into Base Color so AO is live-visible in Cycles/EEVEE!)
    t_ao = nodes.get(TOGGLE_AO)
    if not t_ao and (sockets["AO"] or t_alb):
        t_ao = nodes.new("ShaderNodeMix")
        t_ao.name = TOGGLE_AO
        t_ao.label = "Toggle AO (Multiply)"
        t_ao.data_type = "RGBA"
        t_ao.blend_type = "MULTIPLY"
        t_ao.clamp_result = True
        t_ao.location = (bsdf.location.x - 180, bsdf.location.y + 180)
        t_ao.inputs["Factor"].default_value = 1.0 if sockets["AO"] else 0.0
        a_in = _get_mix_input(t_ao, "A")
        b_in = _get_mix_input(t_ao, "B")
        if t_alb:
            links.new(t_alb.outputs["Result"], a_in)
        elif sockets["ALBEDO"]:
            links.new(sockets["ALBEDO"], a_in)
        else:
            a_in.default_value = tuple(bsdf.inputs["Base Color"].default_value)
        if sockets["AO"]:
            links.new(sockets["AO"], b_in)
        else:
            b_in.default_value = (1.0, 1.0, 1.0, 1.0)
        links.new(t_ao.outputs["Result"], bsdf.inputs["Base Color"])
    elif t_ao and sockets["AO"]:
        # Ensure PBR_TOGGLE_AO.B is wired to the real AO socket (repairs any old Albedo link)
        b_in = _get_mix_input(t_ao, "B")
        if b_in and (not b_in.is_linked or b_in.links[0].from_socket != sockets["AO"]):
            for lk in list(b_in.links):
                links.remove(lk)
            links.new(sockets["AO"], b_in)
    elif t_alb and not t_ao:
        links.new(t_alb.outputs["Result"], bsdf.inputs["Base Color"])

    # 3. Roughness Tune (MapRange for Contrast + Min/Max) + Toggle (A = 0.5 satin, B = Tuned Roughness)
    tune_rough = nodes.get(TUNE_ROUGHNESS)
    if not tune_rough and sockets["ROUGHNESS"]:
        tune_rough = nodes.new("ShaderNodeMapRange")
        tune_rough.name = TUNE_ROUGHNESS
        tune_rough.label = "Tune Roughness (Contrast/Min/Max)"
        tune_rough.clamp = True
        tune_rough.location = (bsdf.location.x - 420, bsdf.location.y - 60)
        links.new(sockets["ROUGHNESS"], tune_rough.inputs["Value"])

    t_rough = nodes.get(TOGGLE_ROUGHNESS)
    if not t_rough and sockets["ROUGHNESS"]:
        t_rough = nodes.new("ShaderNodeMix")
        t_rough.name = TOGGLE_ROUGHNESS
        t_rough.label = "Toggle Roughness"
        t_rough.data_type = "FLOAT"
        t_rough.location = (bsdf.location.x - 220, bsdf.location.y - 40)
        t_rough.inputs["Factor"].default_value = 1.0
        _get_mix_input(t_rough, "A").default_value = 0.5
        links.new(tune_rough.outputs["Result"] if tune_rough else sockets["ROUGHNESS"], _get_mix_input(t_rough, "B"))
        links.new(t_rough.outputs["Result"], bsdf.inputs["Roughness"])
    elif t_rough and tune_rough:
        b_in = _get_mix_input(t_rough, "B")
        if b_in and (not b_in.is_linked or b_in.links[0].from_node != tune_rough):
            for lk in list(b_in.links):
                links.remove(lk)
            links.new(tune_rough.outputs["Result"], b_in)

    # 4. Metallic Tune (Multiply Boost) + Toggle (A = 0.0 non-metal, B = Tuned Metallic)
    tune_met = nodes.get(TUNE_METALLIC)
    if not tune_met and sockets["METALLIC"]:
        tune_met = nodes.new("ShaderNodeMath")
        tune_met.name = TUNE_METALLIC
        tune_met.label = "Tune Metallic (Boost)"
        tune_met.operation = "MULTIPLY"
        tune_met.use_clamp = True
        tune_met.location = (bsdf.location.x - 420, bsdf.location.y + 40)
        tune_met.inputs[1].default_value = 1.0
        links.new(sockets["METALLIC"], tune_met.inputs[0])

    t_met = nodes.get(TOGGLE_METALLIC)
    if not t_met and sockets["METALLIC"]:
        t_met = nodes.new("ShaderNodeMix")
        t_met.name = TOGGLE_METALLIC
        t_met.label = "Toggle Metallic"
        t_met.data_type = "FLOAT"
        t_met.location = (bsdf.location.x - 220, bsdf.location.y + 40)
        t_met.inputs["Factor"].default_value = 1.0
        _get_mix_input(t_met, "A").default_value = 0.0
        links.new(tune_met.outputs["Value"] if tune_met else sockets["METALLIC"], _get_mix_input(t_met, "B"))
        links.new(t_met.outputs["Result"], bsdf.inputs["Metallic"])
    elif t_met and tune_met:
        b_in = _get_mix_input(t_met, "B")
        if b_in and (not b_in.is_linked or b_in.links[0].from_node != tune_met):
            for lk in list(b_in.links):
                links.remove(lk)
            links.new(tune_met.outputs["Value"], b_in)

    return out_node, bsdf, em, sockets


def _iter_prop_materials():
    col = bpy.data.collections.get(PROP_COLLECTION)
    mats = set()
    if col:
        for obj in col.all_objects:
            if obj.type == "MESH":
                for slot in obj.material_slots:
                    if slot.material:
                        mats.add(slot.material)
    return mats


def apply_map_toggles(scene):
    """Apply live map toggles AND PBR tuning sliders (Roughness, Albedo, AO, Metallic, Normal) to all Test_Prop materials."""
    use_albedo = getattr(scene, "pbr_use_albedo", True)
    use_ao = getattr(scene, "pbr_use_ao", True)
    use_rough = getattr(scene, "pbr_use_roughness", True)
    use_metal = getattr(scene, "pbr_use_metallic", True)
    use_normal = getattr(scene, "pbr_use_normal", True)

    rough_min = getattr(scene, "pbr_rough_min", 0.0)
    rough_max = getattr(scene, "pbr_rough_max", 1.0)
    rough_contrast = max(getattr(scene, "pbr_rough_contrast", 1.0), 0.05)
    albedo_bright = getattr(scene, "pbr_albedo_brightness", 1.0)
    albedo_sat = getattr(scene, "pbr_albedo_saturation", 1.0)
    ao_strength = getattr(scene, "pbr_ao_strength", 1.0)
    normal_strength = getattr(scene, "pbr_normal_strength", 1.0)
    metallic_boost = getattr(scene, "pbr_metallic_boost", 1.0)

    half_span = 0.5 / rough_contrast
    from_min = 0.5 - half_span
    from_max = 0.5 + half_span

    for mat in _iter_prop_materials():
        info = ensure_pbr_inspector_nodes(mat)
        if not info:
            continue
        _, bsdf, _, sockets = info
        nodes = mat.node_tree.nodes

        tune_alb = nodes.get(TUNE_ALBEDO)
        if tune_alb:
            tune_alb.inputs["Saturation"].default_value = albedo_sat
            tune_alb.inputs["Value"].default_value = albedo_bright

        t_alb = nodes.get(TOGGLE_ALBEDO)
        if t_alb:
            t_alb.inputs["Factor"].default_value = 1.0 if use_albedo else 0.0

        t_ao = nodes.get(TOGGLE_AO)
        if t_ao:
            t_ao.inputs["Factor"].default_value = (ao_strength if (use_ao and sockets["AO"]) else 0.0)

        tune_rough = nodes.get(TUNE_ROUGHNESS)
        if tune_rough:
            tune_rough.inputs["From Min"].default_value = from_min
            tune_rough.inputs["From Max"].default_value = from_max
            tune_rough.inputs["To Min"].default_value = rough_min
            tune_rough.inputs["To Max"].default_value = rough_max

        t_rough = nodes.get(TOGGLE_ROUGHNESS)
        if t_rough:
            t_rough.inputs["Factor"].default_value = 1.0 if use_rough else 0.0

        tune_met = nodes.get(TUNE_METALLIC)
        if tune_met:
            tune_met.inputs[1].default_value = metallic_boost

        t_met = nodes.get(TOGGLE_METALLIC)
        if t_met:
            t_met.inputs["Factor"].default_value = 1.0 if use_metal else 0.0

        nmap = _find_normal_map_node(bsdf)
        if nmap:
            nmap.inputs["Strength"].default_value = (normal_strength if use_normal else 0.0)


def apply_pbr_mode(mode):
    """Switch every material on objects in Test_Prop collection to the requested inspection mode."""
    for mat in _iter_prop_materials():
        info = ensure_pbr_inspector_nodes(mat)
        if not info:
            continue
        out_node, bsdf, em, sockets = info
        nt = mat.node_tree
        links = nt.links

        # Clear existing surface links on Output
        for lk in list(out_node.inputs["Surface"].links):
            links.remove(lk)
        for lk in list(em.inputs["Color"].links):
            links.remove(lk)

        if mode == "BEAUTY":
            links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])
        else:
            src_sock = sockets.get(mode)
            if src_sock:
                links.new(src_sock, em.inputs["Color"])
            else:
                # Clear visual cue if channel is missing on this prop (magenta = missing map!)
                if mode == "METALLIC":
                    em.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
                elif mode == "AO":
                    em.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
                else:
                    em.inputs["Color"].default_value = (1.0, 0.0, 1.0, 1.0)
            links.new(em.outputs["Emission"], out_node.inputs["Surface"])

    # Sync live map toggles whenever switching modes
    scene = bpy.context.scene
    apply_map_toggles(scene)

    # Use AgX for Beauty lookdev, Standard for accurate linear/data inspection!
    try:
        scene.view_settings.view_transform = "AgX" if mode == "BEAUTY" else "Standard"
        scene.view_settings.look = "AgX - Punchy" if mode == "BEAUTY" else "None"
    except Exception:
        try:
            scene.view_settings.view_transform = "Filmic" if mode == "BEAUTY" else "Standard"
        except Exception:
            pass


def clear_and_load_glb(filepath, target_height_m=1.0):
    """Remove previous prop in Test_Prop, import new GLB, center & ground at Z=0, normalize size."""
    scene = bpy.context.scene
    col = bpy.data.collections.get(PROP_COLLECTION)
    if not col:
        col = bpy.data.collections.new(PROP_COLLECTION)
        scene.collection.children.link(col)

    # Remove old objects in Test_Prop
    for obj in list(col.all_objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    # Track existing objects before import
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=filepath)
    imported = [o for o in bpy.data.objects if o not in before]

    # Move all imported objects exclusively into Test_Prop collection
    for obj in imported:
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        col.objects.link(obj)

    # Compute combined world bounding box of imported meshes
    bpy.context.view_layer.update()
    meshes = [o for o in imported if o.type == "MESH"]
    if not meshes:
        return imported

    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for m in meshes:
        for corner in m.bound_box:
            wc = m.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, wc.x)
            min_v.y = min(min_v.y, wc.y)
            min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x)
            max_v.y = max(max_v.y, wc.y)
            max_v.z = max(max_v.z, wc.z)

    size = max_v - min_v
    max_dim = max(size.x, size.y, size.z, 1e-4)
    scale_factor = target_height_m / max_dim
    center_xy = Vector(((min_v.x + max_v.x) * 0.5, (min_v.y + max_v.y) * 0.5, min_v.z))

    # Parent top-level imported objects to a clean turntable empty at origin
    root = bpy.data.objects.new("Prop_Root", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.25
    col.objects.link(root)

    for obj in imported:
        if obj.parent is None:
            obj.location = (obj.location - center_xy) * scale_factor
            obj.scale = obj.scale * scale_factor
            obj.parent = root

    bpy.context.view_layer.update()
    # Wire PBR inspector on all imported materials and restore current mode
    mode = getattr(scene, "pbr_inspect_mode", "BEAUTY")
    apply_pbr_mode(mode)
    return imported


def _on_mode_update(self, context):
    apply_pbr_mode(self.pbr_inspect_mode)


def _on_toggle_update(self, context):
    apply_map_toggles(self)


class PROPBENCH_OT_SetMode(bpy.types.Operator):
    bl_idname = "propbench.set_mode"
    bl_label = "Set PBR Inspection Mode"
    mode: bpy.props.StringProperty(default="BEAUTY")

    def execute(self, context):
        context.scene.pbr_inspect_mode = self.mode
        return {"FINISHED"}


class PROPBENCH_OT_EnableAllMaps(bpy.types.Operator):
    bl_idname = "propbench.enable_all_maps"
    bl_label = "Enable All Maps"
    bl_description = "Turn Albedo, AO, Roughness, Metallic, and Normal maps back ON"

    def execute(self, context):
        scene = context.scene
        scene.pbr_use_albedo = True
        scene.pbr_use_ao = True
        scene.pbr_use_roughness = True
        scene.pbr_use_metallic = True
        scene.pbr_use_normal = True
        apply_map_toggles(scene)
        return {"FINISHED"}


class PROPBENCH_OT_LoadGLB(bpy.types.Operator, ImportHelper):
    bl_idname = "propbench.load_glb"
    bl_label = "Load New GLB Prop"
    filename_ext = ".glb"
    filter_glob: bpy.props.StringProperty(default="*.glb;*.gltf", options={"HIDDEN"})

    def execute(self, context):
        clear_and_load_glb(self.filepath, target_height_m=1.0)
        self.report({"INFO"}, f"Loaded prop: {os.path.basename(self.filepath)}")
        return {"FINISHED"}


class PROPBENCH_OT_RenderAllChannels(bpy.types.Operator):
    bl_idname = "propbench.render_all_channels"
    bl_label = "Render All 6 PBR Channels"

    def execute(self, context):
        scene = context.scene
        out_dir = bpy.path.abspath("//renders")
        os.makedirs(out_dir, exist_ok=True)
        prev_mode = scene.pbr_inspect_mode
        prev_samples = scene.cycles.samples if scene.render.engine == "CYCLES" else 32
        for mode_id, _, _ in MODES:
            scene.pbr_inspect_mode = mode_id
            if scene.render.engine == "CYCLES":
                scene.cycles.samples = prev_samples if mode_id == "BEAUTY" else 8
            scene.render.filepath = os.path.join(out_dir, f"{mode_id.lower()}.png")
            bpy.ops.render.render(write_still=True)
        if scene.render.engine == "CYCLES":
            scene.cycles.samples = prev_samples
        scene.pbr_inspect_mode = prev_mode
        self.report({"INFO"}, f"Rendered all 6 PBR passes to {out_dir}")
        return {"FINISHED"}


MODE_TOGGLE_PROP = {
    "ALBEDO": "pbr_use_albedo",
    "ROUGHNESS": "pbr_use_roughness",
    "METALLIC": "pbr_use_metallic",
    "AO": "pbr_use_ao",
    "NORMAL": "pbr_use_normal",
}


class PROPBENCH_OT_ResetControls(bpy.types.Operator):
    bl_idname = "propbench.reset_controls"
    bl_label = "Reset PBR Sliders"
    bl_description = "Reset Roughness, Albedo, AO, Metallic, and Normal sliders back to defaults"

    def execute(self, context):
        scene = context.scene
        for prop_name, _, _, default, _, _ in TUNE_PROPS:
            setattr(scene, prop_name, default)
        apply_map_toggles(scene)
        return {"FINISHED"}


class PROPBENCH_PT_MainPanel(bpy.types.Panel):
    bl_label = "Prop Lookdev & PBR Bench"
    bl_idname = "PROPBENCH_PT_MainPanel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Prop Bench"

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        box = layout.box()
        box.label(text="1. Load Prop (.glb)", icon="IMPORT")
        box.operator("propbench.load_glb", icon="MESH_CUBE")

        box2 = layout.box()
        box2.label(text="2. Inspect PBR & Toggle Maps", icon="SHADING_TEXTURE")
        col = box2.column(align=True)
        for mode_id, label, _ in MODES:
            row = col.row(align=True)
            op = row.operator(
                "propbench.set_mode",
                text=label,
                depress=(scene.pbr_inspect_mode == mode_id),
            )
            op.mode = mode_id
            prop_name = MODE_TOGGLE_PROP.get(mode_id)
            if prop_name:
                is_on = getattr(scene, prop_name, True)
                row.prop(
                    scene,
                    prop_name,
                    text="",
                    icon="HIDE_OFF" if is_on else "HIDE_ON",
                    toggle=True,
                )
            else:
                # Beside Full PBR (Beauty): 1-click Reset All Maps button
                row.operator("propbench.enable_all_maps", text="", icon="LOOP_BACK")

        box_c = layout.box()
        head = box_c.row()
        head.label(text="3. PBR Material Controls", icon="PREFERENCES")
        head.operator("propbench.reset_controls", text="", icon="LOOP_BACK")
        ccol = box_c.column(align=True)
        ccol.prop(scene, "pbr_rough_contrast", slider=True)
        rrow = ccol.row(align=True)
        rrow.prop(scene, "pbr_rough_min", text="Min", slider=True)
        rrow.prop(scene, "pbr_rough_max", text="Max", slider=True)
        ccol.separator(factor=0.5)
        ccol.prop(scene, "pbr_albedo_brightness", slider=True)
        ccol.prop(scene, "pbr_albedo_saturation", slider=True)
        ccol.separator(factor=0.5)
        ccol.prop(scene, "pbr_normal_strength", slider=True)
        ccol.prop(scene, "pbr_ao_strength", slider=True)
        ccol.prop(scene, "pbr_metallic_boost", slider=True)

        box3 = layout.box()
        box3.label(text="4. Batch Render Passes", icon="RENDER_STILL")
        box3.operator("propbench.render_all_channels", icon="RENDER_RESULT")


CLASSES = (
    PROPBENCH_OT_SetMode,
    PROPBENCH_OT_EnableAllMaps,
    PROPBENCH_OT_ResetControls,
    PROPBENCH_OT_LoadGLB,
    PROPBENCH_OT_RenderAllChannels,
    PROPBENCH_PT_MainPanel,
)

TOGGLE_PROPS = (
    ("pbr_use_albedo", "Use Albedo Map", "Toggle Albedo texture vs neutral 50% grey clay"),
    ("pbr_use_ao", "Use AO Map", "Toggle Baked Ambient Occlusion multiplied into Base Color"),
    ("pbr_use_roughness", "Use Roughness Map", "Toggle Roughness map vs uniform 0.5 satin"),
    ("pbr_use_metallic", "Use Metallic Map", "Toggle Metallic map vs 0.0 non-metal"),
    ("pbr_use_normal", "Use Normal Map", "Toggle Normal Map strength (1.0 vs 0.0)"),
)

TUNE_PROPS = (
    ("pbr_rough_contrast",    "Roughness Contrast", "Stretch or soften roughness variation around 0.5", 1.0, 0.1, 3.0),
    ("pbr_rough_min",         "Roughness Min",      "Minimum output roughness (0 = mirror glossy)",   0.0, 0.0, 1.0),
    ("pbr_rough_max",         "Roughness Max",      "Maximum output roughness (1 = pure matte)",      1.0, 0.0, 1.0),
    ("pbr_albedo_brightness", "Albedo Brightness",  "Multiply Albedo value/brightness",               1.0, 0.2, 2.0),
    ("pbr_albedo_saturation", "Albedo Saturation",  "Adjust Albedo color saturation",                 1.0, 0.0, 2.0),
    ("pbr_normal_strength",   "Normal Strength",    "Scale tangent-space normal map intensity",       1.0, 0.0, 2.0),
    ("pbr_ao_strength",       "AO Strength",        "Strength of baked AO multiplied into BaseColor", 1.0, 0.0, 1.0),
    ("pbr_metallic_boost",    "Metallic Boost",     "Multiply Metallic map (clamped 0..1)",           1.0, 0.0, 2.0),
)


def register():
    bpy.types.Scene.pbr_inspect_mode = bpy.props.EnumProperty(
        name="PBR Channel",
        items=MODES,
        default="BEAUTY",
        update=_on_mode_update,
    )
    for prop_name, label, desc in TOGGLE_PROPS:
        setattr(
            bpy.types.Scene,
            prop_name,
            bpy.props.BoolProperty(
                name=label,
                description=desc,
                default=True,
                update=_on_toggle_update,
            ),
        )
    for prop_name, label, desc, default, vmin, vmax in TUNE_PROPS:
        setattr(
            bpy.types.Scene,
            prop_name,
            bpy.props.FloatProperty(
                name=label,
                description=desc,
                default=default,
                min=vmin,
                max=vmax,
                update=_on_toggle_update,
            ),
        )
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    if hasattr(bpy.types.Scene, "pbr_inspect_mode"):
        del bpy.types.Scene.pbr_inspect_mode
    for prop_name, _, _ in TOGGLE_PROPS:
        if hasattr(bpy.types.Scene, prop_name):
            delattr(bpy.types.Scene, prop_name)
    for prop_name, _, _, _, _, _ in TUNE_PROPS:
        if hasattr(bpy.types.Scene, prop_name):
            delattr(bpy.types.Scene, prop_name)


if __name__ == "__main__":
    try:
        unregister()
    except Exception:
        pass
    register()
