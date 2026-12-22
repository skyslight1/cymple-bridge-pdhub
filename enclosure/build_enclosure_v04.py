import os
import math
import bpy

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT_DIR, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
MM = 0.001

# --- Compact v0.4 dimensions (mm) — FLAT 3007 TOP-DOWN FAN EDITION ---
PCB_W, PCB_D, PCB_T = 86.0, 62.0, 1.6
CLEAR = 0.6
WALL = 2.4
FLOOR = 2.2
STANDOFF_H = 3.0
SPLIT_Z = 16.0
OUT_H = 26.1          # B3 fix: +0.6mm for thicker 2.6mm top lid (keeps internal height & fan Z exact!)
LID_TOP_T = 2.6
LIP_H = 1.6
LIP_T = 0.9

IN_W = PCB_W + 2 * CLEAR     # 87.2
IN_D = PCB_D + 2 * CLEAR     # 63.2
OUT_W = IN_W + 2 * WALL      # 92.0
OUT_D = IN_D + 2 * WALL      # 68.0
PCB_X0 = WALL + CLEAR        # 3.0
PCB_Y0 = WALL + CLEAR        # 3.0
PCB_Z_BOT = FLOOR + STANDOFF_H   # 5.2
PCB_Z_TOP = PCB_Z_BOT + PCB_T    # 6.8

HOLES_MM = [(3.5, 3.5), (82.5, 3.5), (3.5, 58.5), (82.5, 58.5)]

# Flat 3007 ultra-thin 5V fan (30x30x7 mm) centered right over CR3520 (PCB 53.3, 27.4)
FAN_X = PCB_X0 + 53.3        # 56.3
FAN_Y = PCB_Y0 + 27.4        # 30.4
FAN_Z_BOT = OUT_H - LID_TOP_T - 7.0   # 16.5 (1.5mm clear above CR3520 fins @ 15.0!)

def add_box(name, x0, y0, z0, x1, y1, z1, mat=None, bevel=0.0):
    cx, cy, cz = (x0 + x1)*0.5*MM, (y0 + y1)*0.5*MM, (z0 + z1)*0.5*MM
    sx, sy, sz = (x1 - x0)*MM, (y1 - y0)*MM, (z1 - z0)*MM
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = (sx, sy, sz)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        m = obj.modifiers.new("Bevel", 'BEVEL'); m.width = bevel*MM; m.segments = 3
        bpy.ops.object.modifier_apply(modifier=m.name)
    if mat: obj.data.materials.append(mat)
    return obj

def add_cyl(name, x, y, z0, z1, r, segs=28, mat=None):
    h = (z1 - z0)*MM
    bpy.ops.mesh.primitive_cylinder_add(vertices=segs, radius=r*MM, depth=h,
                                        location=(x*MM, y*MM, (z0 + z1)*0.5*MM))
    obj = bpy.context.active_object
    obj.name = name
    if mat: obj.data.materials.append(mat)
    return obj

def bool_op(target, cutter, op='DIFFERENCE'):
    m = target.modifiers.new(f"B_{op}", 'BOOLEAN')
    m.operation = op; m.solver = 'EXACT'; m.object = cutter
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.data.objects.remove(cutter, do_unlink=True)

def make_mat(name, rgba, rough=0.45, metal=0.0):
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    b = mat.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = rgba
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return mat

mat_base = make_mat("PETG_Slate", (0.14, 0.16, 0.20, 1.0), 0.46)
mat_lid  = make_mat("PETG_CoolGrey", (0.28, 0.31, 0.36, 1.0), 0.42)
mat_pcb  = make_mat("PCB_Green", (0.04, 0.15, 0.09, 1.0), 0.55)
mat_hs   = make_mat("Alum_Black", (0.07, 0.07, 0.08, 1.0), 0.34, 0.88)
mat_hs_s = make_mat("Alum_Silver", (0.72, 0.74, 0.78, 1.0), 0.28, 0.92)
mat_fan  = make_mat("Fan_Dark", (0.08, 0.09, 0.12, 1.0), 0.50)
mat_ant  = make_mat("Ceramic_Ant", (0.78, 0.25, 0.22, 1.0), 0.40)
mat_sw   = make_mat("Switch_Metal", (0.65, 0.67, 0.70, 1.0), 0.25, 0.90)

# === 1. BASE SHELL (Z = 0 .. SPLIT_Z) ===
base = add_box("Base_Shell", 0, 0, 0, OUT_W, OUT_D, SPLIT_Z, mat=mat_base, bevel=1.8)
cav  = add_box("Base_Cav", WALL, WALL, FLOOR, OUT_W - WALL, OUT_D - WALL, SPLIT_Z + 2.0)
bool_op(base, cav, 'DIFFERENCE')

# 4x M2.5 corner standoffs (also accept long M2.5 clamping screws through Top Lid!)
for i, (hx, hy) in enumerate(HOLES_MM):
    gx, gy = PCB_X0 + hx, PCB_Y0 + hy
    boss = add_cyl(f"SO_{i}", gx, gy, FLOOR - 0.1, PCB_Z_BOT, 3.0, 24)
    bool_op(base, boss, 'UNION')
    hole = add_cyl(f"SOH_{i}", gx, gy, FLOOR + 0.5, PCB_Z_BOT + 0.5, 1.08, 20)
    bool_op(base, hole, 'DIFFERENCE')

# Front wall cutouts (Y = 0) — EXACT v0.4 PCB coordinates! (W1: lower USBC1/2 Z + wider SW1 bridge)
front_cuts = [
    ("Cut_USBC1", PCB_X0 + 14.2, 8.4, 12.8, 7.4),   # Quest 2 (Z=4.7..12.1)
    ("Cut_PDIN",  PCB_X0 + 36.1, 10.5, 12.6, 7.2),  # 13x10 PD Decoy
    ("Cut_SW1",   PCB_X0 + 47.8, 9.1,  6.4, 5.2),   # SW1: USBC2 ON/OFF (1.2mm solid bridge to USBC2!)
    ("Cut_USBC2", PCB_X0 + 57.9, 8.4, 11.4, 7.4),   # External 5V (Z=4.7..12.1)
    ("Cut_SW2",   PCB_X0 + 69.1, 9.1,  7.4, 5.2),   # SW2: 5V AUX ON/OFF
    ("Cut_AUX",   PCB_X0 + 79.0, 9.2,  7.5, 4.8),   # 5V AUX wire slot
]
for nm, cx, cz, cw, ch in front_cuts:
    c = add_box(nm, cx - cw/2, -1.0, cz - ch/2, cx + cw/2, WALL + 1.0, cz + ch/2)
    bool_op(base, c, 'DIFFERENCE')

# Side exhaust grille slots (LEFT near S3 + RIGHT near CR3520)
for iy in range(4):
    gy0 = 16.0 + iy * 9.5
    for gz in [7.2, 11.2]:
        bool_op(base, add_box(f"ExL_{iy}_{gz}", -1.0, gy0, gz, WALL + 1.0, gy0 + 6.8, gz + 2.2), 'DIFFERENCE')
        bool_op(base, add_box(f"ExR_{iy}_{gz}", OUT_W - WALL - 1.0, gy0, gz, OUT_W + 1.0, gy0 + 6.8, gz + 2.2), 'DIFFERENCE')

# === 2. TOP LID (Z = SPLIT_Z .. OUT_H) ===
lid = add_box("Top_Lid", 0, 0, SPLIT_Z, OUT_W, OUT_D, OUT_H, mat=mat_lid, bevel=1.8)
lid_cav = add_box("Lid_Cav", WALL, WALL, SPLIT_Z - 1.0, OUT_W - WALL, OUT_D - WALL, OUT_H - LID_TOP_T)
bool_op(lid, lid_cav, 'DIFFERENCE')

# Internal corner screw pillars hanging down to PCB top (B3 fix: 1.7mm floor, 0.8mm ring!)
for i, (hx, hy) in enumerate(HOLES_MM):
    gx, gy = PCB_X0 + hx, PCB_Y0 + hy
    pb = add_cyl(f"LP_{i}", gx, gy, PCB_Z_TOP + 0.2, OUT_H - LID_TOP_T + 0.1, 3.2, 24)
    bool_op(lid, pb, 'UNION')
    ph = add_cyl(f"LPH_{i}", gx, gy, PCB_Z_TOP - 0.5, OUT_H + 0.5, 1.4, 20)
    bool_op(lid, ph, 'DIFFERENCE')
    cb = add_cyl(f"LCB_{i}", gx, gy, OUT_H - 0.9, OUT_H + 0.5, 2.4, 20)
    bool_op(lid, cb, 'DIFFERENCE')

# Internal 3007 Fan Retention Frame (B2 fix: ±16.6 gives 30.4x30.4mm clear pocket for 30x30x7mm fan!)
for dx in (-16.6, 16.6):
    for dy in (-16.6, 16.6):
        tab = add_box("FTab", FAN_X + dx - 1.4, FAN_Y + dy - 1.4, FAN_Z_BOT - 0.2,
                      FAN_X + dx + 1.4, FAN_Y + dy + 1.4, OUT_H - LID_TOP_T + 0.1)
        bool_op(lid, tab, 'UNION')

# Alignment lip
lip = add_box("Lip", WALL + 0.25, WALL + 0.25, SPLIT_Z - LIP_H, OUT_W - WALL - 0.25, OUT_D - WALL - 0.25, SPLIT_Z + 0.5)
lip_in = add_box("LipIn", WALL + 0.25 + LIP_T, WALL + 0.25 + LIP_T, SPLIT_Z - LIP_H - 0.5,
                 OUT_W - WALL - 0.25 - LIP_T, OUT_D - WALL - 0.25 - LIP_T, SPLIT_Z + 1.0)
bool_op(lip, lip_in, 'DIFFERENCE')
bool_op(lid, lip, 'UNION')

# Top intake grille over flat 3007 fan (W5: 18mm wide, leaves 1.65mm solid rings to 24x24mm M2.5 holes!)
for iy in range(5):
    vy = FAN_Y - 8.4 + iy * 3.8
    bool_op(lid, add_box(f"TopIn_{iy}", FAN_X - 9.0, vy, OUT_H - LID_TOP_T - 1.0, FAN_X + 9.0, vy + 2.0, OUT_H + 1.0), 'DIFFERENCE')
# 4x M2.5 fan mounting thru-holes (24x24mm square, completely clear of 16mm grille!)
for dx in (-12.0, 12.0):
    for dy in (-12.0, 12.0):
        bool_op(lid, add_cyl("FMH", FAN_X + dx, FAN_Y + dy, OUT_H - LID_TOP_T - 1.0, OUT_H + 1.0, 1.35, 20), 'DIFFERENCE')

# Passive secondary vent slots over ESP32-S3 heatsink (keeps ceramic antenna edge solid!)
for iv in range(3):
    vy = PCB_Y0 + 37.5 + iv * 3.8
    bool_op(lid, add_box(f"S3Vent_{iv}", PCB_X0 + 10.0, vy, OUT_H - LID_TOP_T - 1.0, PCB_X0 + 22.0, vy + 1.8, OUT_H + 1.0), 'DIFFERENCE')

# Export STLs (Lid flipped upside-down for zero-support printing!)
def export_stl(obj, path):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True); bpy.context.view_layer.objects.active = obj
    if hasattr(bpy.ops.wm, "stl_export"):
        bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True, global_scale=1000.0)
    else:
        bpy.ops.export_mesh.stl(filepath=path, use_selection=True, global_scale=1000.0)

export_stl(base, os.path.join(OUT_DIR, "Base_Shell_v04.stl"))
lp = lid.copy(); lp.data = lid.data.copy(); bpy.context.collection.objects.link(lp)
lp.rotation_euler = (math.pi, 0, 0)
bpy.context.view_layer.update()
import mathutils
bb = [lp.matrix_world @ mathutils.Vector(c) for c in lp.bound_box]
lp.location.x -= min(v.x for v in bb)
lp.location.y -= min(v.y for v in bb)
lp.location.z -= min(v.z for v in bb)
export_stl(lp, os.path.join(OUT_DIR, "Top_Lid_v04.stl"))
bpy.data.objects.remove(lp, do_unlink=True)

# === 3. INTERNAL HARDWARE MOCKUPS (for visual verification!) ===
add_box("Ref_PCB", PCB_X0, PCB_Y0, PCB_Z_BOT, PCB_X0 + PCB_W, PCB_Y0 + PCB_D, PCB_Z_TOP, mat=mat_pcb)

# S3 VERTICAL (antenna UP +Y, USB-C DOWN -Y)
s3_x, s3_y = PCB_X0 + 14.7, PCB_Y0 + 44.2
add_box("Ref_S3", s3_x - 9.0, s3_y - 11.75, PCB_Z_TOP + 2.5, s3_x + 9.0, s3_y + 11.75, PCB_Z_TOP + 4.1, mat=mat_pcb)
add_box("Ref_S3_Ant", s3_x - 4.0, s3_y + 7.5, PCB_Z_TOP + 4.1, s3_x + 4.0, s3_y + 11.2, PCB_Z_TOP + 5.5, mat=mat_ant)
add_box("Ref_S3_HS", s3_x - 5.0, s3_y - 5.0, PCB_Z_TOP + 4.8, s3_x + 5.0, s3_y + 5.0, PCB_Z_TOP + 9.8, mat=mat_hs_s)

# NRF HORIZONTAL (antenna RIGHT +X, orthogonal!)
nr_x, nr_y = PCB_X0 + 57.4, PCB_Y0 + 49.8
add_box("Ref_NRF", nr_x - 16.5, nr_y - 9.0, PCB_Z_TOP + 2.5, nr_x + 16.5, nr_y + 9.0, PCB_Z_TOP + 4.1, mat=mat_pcb)
add_box("Ref_NRF_Ant", nr_x + 12.0, nr_y - 4.0, PCB_Z_TOP + 4.1, nr_x + 15.8, nr_y + 4.0, PCB_Z_TOP + 5.5, mat=mat_ant)

# CR3520 (42x24x8.2mm) with TRUE Y-axis black fins right under 3007 flat fan!
cr_x, cr_y = PCB_X0 + 53.3, PCB_Y0 + 27.4
add_box("Ref_CR3520", cr_x - 21.0, cr_y - 12.0, PCB_Z_TOP, cr_x + 21.0, cr_y + 12.0, PCB_Z_TOP + 3.5, mat=mat_pcb)
add_box("Ref_CR_HS", cr_x - 9.0, cr_y - 10.0, PCB_Z_TOP + 3.5, cr_x + 9.0, cr_y + 10.0, PCB_Z_TOP + 5.0, mat=mat_hs)
for fi in range(7):
    fx = cr_x - 8.2 + fi * 2.5
    add_box(f"Ref_CR_Fin{fi}", fx, cr_y - 10.0, PCB_Z_TOP + 5.0, fx + 1.0, cr_y + 10.0, PCB_Z_TOP + 8.2, mat=mat_hs)

# Flat 3007 fan sitting snugly inside lid (Z = 16.5 .. 23.5mm)
fm = add_box("Ref_Fan3007", FAN_X - 15.0, FAN_Y - 15.0, FAN_Z_BOT, FAN_X + 15.0, FAN_Y + 15.0, FAN_Z_BOT + 7.0, mat=mat_fan, bevel=1.5)
bool_op(fm, add_cyl("FCut", FAN_X, FAN_Y, FAN_Z_BOT - 1.0, FAN_Z_BOT + 8.0, 13.0, 32), 'DIFFERENCE')
add_cyl("FHub", FAN_X, FAN_Y, FAN_Z_BOT + 1.0, FAN_Z_BOT + 6.0, 6.0, 24, mat=mat_fan)

for nm, cx, cz, cw, ch in front_cuts[:5]:
    add_box(f"Ref_{nm}", cx - cw/2 + 1.0, -0.3, cz - ch/2 + 0.8, cx + cw/2 - 1.0, 7.0, cz + ch/2 - 0.8, mat=mat_sw)

bpy.ops.export_scene.gltf(filepath=os.path.join(OUT_DIR, "CymplePDHub_v04_Preview.glb"), export_format='GLB')
print("V04_DONE", OUT_W, OUT_D, OUT_H)
