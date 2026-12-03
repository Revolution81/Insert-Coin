"""Writes secure-chip-case-P1S.3mf: a Bambu Studio project with both case
parts on one plate, laid out for printing, with their settings attached.

It carries no printer or filament presets of its own, on purpose: Bambu
Studio keeps the printer and filament you have selected (P1S 0.4, whatever
is loaded) and applies, per part and per plate:

  plate: Bambu Cool Plate SuperTack
  both:  Arachne walls (thin snap tabs print true to size)
  tray:  0.12 mm layers, 4 walls, 100% infill, tree supports from the
         build plate only with 3 interface layers, 4 mm outer brim
  lid:   0.12 mm layers, 4 walls, 100% infill, no supports, no brim

Format follows Bambu Studio's own 3MF reader (src/libslic3r/Format/bbs_3mf.cpp)
and its sample projects: per-object settings are <metadata key value> under
<object> in Metadata/model_settings.config, the plate's bed type is its
"bed_type" metadata.
"""
import io
import os
import uuid
import zipfile
from datetime import date

import cadquery as cq

import gen_case as G

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "secure-chip-case-P1S.3mf")
APP = "BambuStudio-02.00.00.00"      # older than current releases: no "newer file" prompt
BED_CENTRE = (128.0, 128.0)          # P1S plate is 256 x 256

# Arachne walls: Bambu's own profiles use "classic", which can drop or mangle
# walls thinner than two lines (the lid's 0.7 mm snap tabs and 0.45 mm tubes
# with a 0.4 nozzle); Arachne prints them at their real width.
COMMON = {"layer_height": "0.12", "wall_loops": "4", "sparse_infill_density": "100%",
          "wall_generator": "arachne"}
PARTS = [
    ("Insert Coin chip case - tray", G.tray, False, -20.0, {
        **COMMON, "enable_support": "1", "support_type": "tree(auto)",
        "support_on_build_plate_only": "1", "support_interface_top_layers": "3",
        "brim_type": "outer_only", "brim_width": "4"}),
    ("Insert Coin chip case - lid", G.lid, True, 20.0, {
        **COMMON, "enable_support": "0", "brim_type": "no_brim"}),
]


def mesh(shape, flip):
    verts, raw = shape.val().tessellate(0.01, 0.1)
    # OCC gives each face its own copy of the edge points: weld them
    index, v, remap = {}, [], []
    for p in verts:
        key = (round(p.x, 5), round(p.y, 5), round(p.z, 5))
        if key not in index:
            index[key] = len(v)
            v.append((p.x, p.y, p.z))
        remap.append(index[key])
    tris = [t for t in ((remap[a], remap[b], remap[c]) for a, b, c in raw) if len(set(t)) == 3]
    if flip:          # roof on the bed: turn 180 degrees about X after welding (a rotation, so
        v = [(x, -y, -z) for x, y, z in v]   # the winding stays right; welding first keeps it exact)
    xs, ys, zs = zip(*v)
    cx, cy, z0 = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs)
    v = [(x - cx, y - cy, z - z0) for x, y, z in v]   # centred, sitting on z = 0
    return v, tris


def check_closed(v, tris, name):
    edges = {}
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            edges[e] = edges.get(e, 0) + 1
    bad = [e for e, n in edges.items() if n != 1 or edges.get((e[1], e[0]), 0) != 1]
    vol = sum((v[a][0] * (v[b][1] * v[c][2] - v[b][2] * v[c][1])
               - v[a][1] * (v[b][0] * v[c][2] - v[b][2] * v[c][0])
               + v[a][2] * (v[b][0] * v[c][1] - v[b][1] * v[c][0])) for a, b, c in tris) / 6
    print(f"{name}: {len(v)} vertices, {len(tris)} triangles, volume {vol:.1f} mm3, "
          f"open/odd edges {len(bad)}")
    assert not bad and vol > 0, name


def object_model(v, tris, inner_id):
    out = io.StringIO()
    out.write('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
              'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
              'xmlns:slic3rpe="http://schemas.slic3r.org/3mf/2017/06" '
              'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" '
              'requiredextensions="p">\n <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
              f' <resources>\n  <object id="{inner_id}" type="model">\n   <mesh>\n    <vertices>\n')
    for x, y, z in v:
        out.write(f'     <vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>\n')
    out.write('    </vertices>\n    <triangles>\n')
    for a, b, c in tris:
        out.write(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>\n')
    out.write('    </triangles>\n   </mesh>\n  </object>\n </resources>\n</model>\n')
    return out.getvalue()


def xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def main():
    today = date.today().isoformat()
    files, comps, items, settings, instances = {}, [], [], [], []
    for i, (name, make, flip, dx, cfg) in enumerate(PARTS):
        v, tris = mesh(make(), flip)
        check_closed(v, tris, name)
        path = f"3D/Objects/object_{i + 1}.model"
        inner = 2 * i + 1                       # ids as Bambu writes them: mesh 1 / object 2, mesh 3 / object 4
        oid = inner + 1
        files[path] = object_model(v, tris, inner)
        comps.append(f'  <object id="{oid}" p:uuid="{uuid.uuid4()}" type="model">\n   <components>\n'
                     f'    <component p:path="/{path}" objectid="{inner}" p:uuid="{uuid.uuid4()}" '
                     f'transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n   </components>\n  </object>\n')
        tx, ty = BED_CENTRE[0] + dx, BED_CENTRE[1]
        items.append(f'  <item objectid="{oid}" p:uuid="{uuid.uuid4()}" '
                     f'transform="1 0 0 0 1 0 0 0 1 {tx:.4f} {ty:.4f} 0" printable="1"/>\n')
        meta = "".join(f'    <metadata key="{k}" value="{xml_escape(val)}"/>\n' for k, val in cfg.items())
        settings.append(f'  <object id="{oid}">\n    <metadata key="name" value="{xml_escape(name)}"/>\n'
                        f'    <metadata key="extruder" value="1"/>\n{meta}'
                        f'    <part id="{inner}" subtype="normal_part">\n'
                        f'      <metadata key="name" value="{xml_escape(name)}"/>\n'
                        f'      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                        f'    </part>\n  </object>\n')
        instances.append(f'    <model_instance>\n      <metadata key="object_id" value="{oid}"/>\n'
                         f'      <metadata key="instance_id" value="0"/>\n'
                         f'      <metadata key="identify_id" value="{100 + i}"/>\n    </model_instance>\n')

    meta_names = ["Application", "BambuStudio:3mfVersion", "CopyRight", "CreationDate", "Description",
                  "Designer", "DesignerCover", "DesignerUserId", "License", "ModificationDate", "Origin", "Title"]
    meta_vals = {"Application": APP, "BambuStudio:3mfVersion": "1", "CreationDate": today,
                 "ModificationDate": today, "Designer": "Revolution81",
                 "Title": "Insert Coin secure chip case v2",
                 "Description": "Tray and lid for the Insert Coin secure chip board v2 (Cardputer Zero)."}
    head = "".join(f' <metadata name="{n}">{xml_escape(meta_vals.get(n, ""))}</metadata>\n' for n in meta_names)
    files["3D/3dmodel.model"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:slic3rpe="http://schemas.slic3r.org/3mf/2017/06" '
        'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n'
        + head + ' <resources>\n' + "".join(comps) + ' </resources>\n'
        + f' <build p:uuid="{uuid.uuid4()}">\n' + "".join(items) + ' </build>\n</model>\n')
    rels = "".join(f' <Relationship Target="/3D/Objects/object_{i + 1}.model" Id="rel-{i + 1}" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
                   for i in range(len(PARTS)))
    files["3D/_rels/3dmodel.model.rels"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships '
        'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n' + rels + '</Relationships>\n')
    files["Metadata/model_settings.config"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + "".join(settings)
        + '  <plate>\n    <metadata key="plater_id" value="1"/>\n'
        '    <metadata key="plater_name" value="Insert Coin chip case"/>\n'
        '    <metadata key="locked" value="false"/>\n'
        '    <metadata key="bed_type" value="Supertack Plate"/>\n'
        + ('    <metadata key="thumbnail_file" value="Metadata/plate_1.png"/>\n'
           if os.path.exists(THUMB) else '')
        + "".join(instances) + '  </plate>\n</config>\n')
    files["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<Types '
        'xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        ' <Default Extension="png" ContentType="image/png"/>\n'
        ' <Default Extension="gcode" ContentType="text/x.gcode"/>\n</Types>\n')
    thumb_rel = (' <Relationship Target="/Metadata/plate_1.png" Id="rel-2" '
                 'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"/>\n'
                 if os.path.exists(THUMB) else '')
    files["_rels/.rels"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships '
        'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n' + thumb_rel + '</Relationships>\n')

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ["[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model", "3D/_rels/3dmodel.model.rels"] \
                + [f"3D/Objects/object_{i + 1}.model" for i in range(len(PARTS))] + ["Metadata/model_settings.config"]:
            z.writestr(name, files[name])
        if os.path.exists(THUMB):
            z.write(THUMB, "Metadata/plate_1.png")
    print(OUT, os.path.getsize(OUT), "bytes")


THUMB = os.path.join(HERE, "plate_1.png")      # optional preview picture for the file browser

if __name__ == "__main__":
    main()
