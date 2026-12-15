"""Build a small stage assembly with FreeCAD, with or without two faults.

Run inside FreeCAD (``freecadcmd build_stage.py``). Two environment
variables steer it:

* ``DOQS_STAGE_OUT``: the folder to write to. It gets ``parts/`` and
  ``assemblies/stage/stage.FCStd``.
* ``DOQS_STAGE_FAULTS``: a comma-separated list of the faults to build in.

The faults are the two of refaqt/aqtuator#268:

* ``frame``: the bolt frame of the base sits at the document root, beside
  the Part. The assembly links ``base#Part``, so the bolt joint cannot find
  it, and a fresh session does not even load it.
* ``sliders``: one carriage on four guide blocks with four Slider joints
  (each block on its rail) and four Fixed joints (block to carriage). Three
  of the Sliders close a loop and are redundant. Without this fault, only
  the block on the reference rail gets a Slider.

The geometry agrees everywhere, so the solve returns 0 in both cases.
"""
import os

import FreeCAD as App

import JointObject

OUT = os.environ["DOQS_STAGE_OUT"]
FAULTS = {f for f in os.environ.get("DOQS_STAGE_FAULTS", "").split(",") if f}
PARTS = os.path.join(OUT, "parts")
ASSEMBLY = os.path.join(OUT, "assemblies", "stage", "stage.FCStd")

V = App.Vector
P = App.Placement
R = App.Rotation

#: The y of the two rails, and the x of the two blocks on each rail.
RAIL_Y = (0.0, 100.0)
BLOCK_X = (0.0, 60.0)

#: A Slider moves along the z axis of its frames, so the slider frames turn
#: their z axis along the rail.
ALONG_X = R(V(0, 1, 0), 90)


def _part_document(name, size, frames, loose=()):
    """A part document: a Part with a box and frames; ``loose`` frames stay outside."""
    doc = App.newDocument(name)
    part = doc.addObject("App::Part", "Part")
    part.Label = name
    box = doc.addObject("Part::Box", "Box")
    box.Length, box.Width, box.Height = size
    part.addObject(box)
    made = {}
    for label, placement in list(frames) + list(loose):
        frame = doc.addObject("Part::LocalCoordinateSystem", "Frame")
        frame.Label = label
        frame.Placement = placement
        if (label, placement) not in loose:
            part.addObject(frame)
        made[label] = frame
    doc.recompute()
    os.makedirs(os.path.join(PARTS, name), exist_ok=True)
    doc.saveAs(os.path.join(PARTS, name, f"{name}.FCStd"))
    return part, made


def main():
    bolt = ("IF_bolt", P(V(200, 50, 10), R()))
    base, base_frames = _part_document(
        "base", (300, 120, 10),
        [(f"IF_rail_{i}", P(V(0, y, 10), R())) for i, y in enumerate(RAIL_Y)]
        + ([] if "frame" in FAULTS else [bolt]),
        loose=[bolt] if "frame" in FAULTS else [])
    rail, rail_frames = _part_document(
        "rail", (300, 15, 15),
        [("IF_base", P()), *[(f"IF_block_{j}", P(V(x, 0, 15), ALONG_X)) for j, x in enumerate(BLOCK_X)]])
    block, block_frames = _part_document(
        "block", (40, 30, 10), [("IF_rail", P(V(), ALONG_X)), ("IF_carriage", P(V(0, 0, 10), R()))])
    carriage, carriage_frames = _part_document(
        "carriage", (120, 130, 10),
        [(f"IF_block_{i}_{j}", P(V(x, y, 0), R())) for i, y in enumerate(RAIL_Y) for j, x in enumerate(BLOCK_X)])
    washer, washer_frames = _part_document("washer", (10, 10, 2), [("IF_base", P())])

    doc = App.newDocument("stage")
    os.makedirs(os.path.dirname(ASSEMBLY), exist_ok=True)
    doc.saveAs(ASSEMBLY)
    assembly = doc.addObject("Assembly::AssemblyObject", "Assembly")
    assembly.Label = "stage"
    joints = assembly.newObject("Assembly::JointGroup", "Joints")

    def link(name, target, at=(0, 0, 0)):
        # Each part starts where the joints put it, like in a real assembly
        # that a person has solved before.
        obj = assembly.newObject("App::Link", name)
        obj.LinkedObject = target
        obj.Placement = P(V(*at), R())
        return obj

    def joint(label, kind, a, frame_a, b, frame_b):
        obj = joints.newObject("App::FeaturePython", "Joint")
        JointObject.Joint(obj, JointObject.JointTypes.index(kind))
        obj.Label = label
        obj.Reference1 = (a, [frame_a.Name + "."])
        obj.Reference2 = (b, [frame_b.Name + "."])
        return obj

    base_link = link("base", base)
    ground = joints.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(ground, base_link)
    carriage_link = link("carriage", carriage, (0, 0, 35))
    washer_link = link("washer", washer, (200, 50, 10))
    for i in range(2):
        rail_link = link(f"rail_{i}", rail, (0, RAIL_Y[i], 10))
        joint(f"Fixed_rail_{i}", "Fixed", base_link, base_frames[f"IF_rail_{i}"],
              rail_link, rail_frames["IF_base"])
        for j in range(2):
            block_link = link(f"block_{i}_{j}", block, (BLOCK_X[j], RAIL_Y[i], 25))
            if (i, j) == (0, 0) or "sliders" in FAULTS:
                joint(f"Slider_{i}_{j}", "Slider", rail_link, rail_frames[f"IF_block_{j}"],
                      block_link, block_frames["IF_rail"])
            joint(f"Fixed_block_{i}_{j}", "Fixed", carriage_link, carriage_frames[f"IF_block_{i}_{j}"],
                  block_link, block_frames["IF_carriage"])
    joint("Fixed_bolt", "Fixed", base_link, base_frames["IF_bolt"], washer_link, washer_frames["IF_base"])
    doc.recompute()
    doc.save()
    print("DOQS_STAGE_BUILT", ASSEMBLY)


main()
