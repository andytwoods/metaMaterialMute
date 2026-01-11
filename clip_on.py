from __future__ import annotations

"""
Clip-on rim cap practice mute (Bb trumpet) – metamaterial-inspired (v6)

What this script does
- Generates a *clip-on* cap that sits over the trumpet bell rim (minimal insertion into the bell).
- Includes:
  - central bore (sets blow feel)
  - junction/manifold cavity under the top
  - detuned helical side channels (labyrinth) embedded in the cap
  - entry ports from cavity -> channels
  - exit vents from channels -> outside air (through the side wall)
  - gasket groove for a soft seal (foam/TPU cord)
  - 3 clip fingers with small hooks to retain on the bell's *outer* rim

Important measurement note
- For a true clip-on design you need the bell *outer* diameter at the rim.
  You provided bell_inner_diameter_mm=123.0 (inner).
  The bell outer diameter depends on brass thickness and rim shape.
- This script therefore models bell outer diameter as:
    bell_outer_diameter_mm = bell_inner_diameter_mm + 2 * bell_rim_wall_thickness_mm
  …and exposes bell_rim_wall_thickness_mm as a parameter (measure if possible).

Install
    pip install cadquery==2.4.0 cadquery-ocp numpy

Outputs
- STEP + STL
"""

from dataclasses import dataclass, field
import math
import warnings
import numpy as np
import cadquery as cq


# ----------------------------
# 1) PARAMETERS
# ----------------------------

@dataclass
class CapParams:
    # instrument interface
    instrument_bore_mm: float = 11.73
    bell_inner_diameter_mm: float = 123.0

    # estimate of rim brass thickness (used to approximate outer diameter at rim)
    # measure if you can – this matters for clip fit
    bell_rim_wall_thickness_mm: float = 0.9

    # fit + seal
    cap_radial_clearance_mm: float = 0.35          # clearance between bell OD and cap ID (before gasket)
    gasket_groove_width_mm: float = 3.0
    gasket_groove_depth_mm: float = 1.4
    gasket_land_mm: float = 1.2                     # flat land between inner opening and groove

    # cap body
    cap_height_above_rim_mm: float = 42.0
    top_wall_mm: float = 3.2
    skirt_thickness_mm: float = 3.0
    skirt_drop_mm: float = 16.0                     # how far the skirt extends down outside the bell

    # minimum solid thickness from any void to outside skin
    min_outer_wall_mm: float = 2.4
    min_bore_wall_mm: float = 2.0
    boolean_margin_mm: float = 0.6

    # airflow (feel)
    central_bore_ratio: float = 0.88
    central_bore_diameter_mm: float = 0.0           # override if >0

    # top junction cavity
    cavity_diameter_mm: float = 46.0
    cavity_height_mm: float = 18.0
    cavity_cone_height_mm: float = 14.0
    cavity_cone_bottom_radius_mm: float = 1.0       # avoid degenerate tip

    # labyrinth channels
    channel_count: int = 2
    channel_inner_diameter_mm: float = 5.5
    channel_lengths_mm: list[float] = field(default_factory=lambda: [580.0, 730.0])

    # helix annulus + height (inside the cap volume)
    helix_inner_diameter_mm: float = 34.0
    helix_outer_diameter_mm: float = 78.0
    helix_height_mm: float = 22.0
    helix_pitch_safety_mm: float = 1.2

    # ports
    port_diameter_mm: float = 5.8
    outside_vent_diameter_mm: float = 5.8
    outside_vent_extra_reach_mm: float = 2.0        # ensures vent starts outside skin

    # clips
    clip_count: int = 3
    clip_width_mm: float = 14.0
    clip_thickness_mm: float = 2.6
    clip_drop_mm: float = 14.0                      # additional drop below rim for the finger (within skirt region)
    clip_hook_depth_mm: float = 1.0                 # inward hook amount under the rim
    clip_hook_height_mm: float = 2.0                # vertical height of the hook feature
    clip_relief_gap_mm: float = 0.5                 # small relief so it can flex onto bell

    # output
    export_step: str = "clipon_metamaterial_cap_v6.step"
    export_stl: str = "clipon_metamaterial_cap_v6.stl"

    def bell_outer_diameter_mm(self) -> float:
        return float(self.bell_inner_diameter_mm + 2.0 * self.bell_rim_wall_thickness_mm)

    def cap_inner_diameter_mm(self) -> float:
        # bell OD + clearance (before gasket compression)
        return float(self.bell_outer_diameter_mm() + 2.0 * self.cap_radial_clearance_mm)

    def resolved_central_bore_mm(self) -> float:
        if self.central_bore_diameter_mm and self.central_bore_diameter_mm > 0:
            return float(self.central_bore_diameter_mm)
        return float(self.instrument_bore_mm * self.central_bore_ratio)


# ----------------------------
# 2) OPTIONAL ACOUSTIC PROXY (for relative tuning)
# ----------------------------

def radiation_impedance_low_ka_flanged(f_hz: np.ndarray, radius_m: float) -> np.ndarray:
    rho0 = 1.204
    c0 = 343.0
    w = 2 * np.pi * f_hz
    k = w / c0
    S = np.pi * radius_m**2
    ka = k * radius_m
    Z0 = rho0 * c0 / S
    return Z0 * (0.5 * ka**2 + 1j * 0.85 * ka)


def viscothermal_propagation_simplified(f_hz: np.ndarray, radius_m: float) -> tuple[np.ndarray, np.ndarray]:
    rho0 = 1.204
    c0 = 343.0
    eta = 1.84e-5
    Pr = 0.71
    gamma_gas = 1.4

    w = 2 * np.pi * f_hz
    delta_v = np.sqrt(2 * eta / (rho0 * w))
    delta_t = delta_v / np.sqrt(Pr)

    eps_v = (1.0 - 1j) * (delta_v / max(radius_m, 1e-9))
    eps_t = (1.0 - 1j) * (delta_t / max(radius_m, 1e-9))

    rho_eff = rho0 * (1 + 2 * eps_v)
    K_eff_inv = (1 / (rho0 * c0**2)) * (1 + (gamma_gas - 1) * 2 * eps_t)

    c_eff = 1 / np.sqrt(rho_eff * K_eff_inv)
    k_complex = w / c_eff

    S = np.pi * radius_m**2
    Zc_vv = (rho_eff * c_eff) / S
    return k_complex, Zc_vv


def acoustic_proxy(p: CapParams) -> dict:
    f = np.linspace(100, 2200, 600)
    r_ch = (p.channel_inner_diameter_mm / 2.0) * 1e-3
    Z_rad = radiation_impedance_low_ka_flanged(f, r_ch)
    Y_total = np.zeros_like(f, dtype=np.complex128)

    for Lmm in p.channel_lengths_mm[: p.channel_count]:
        Lm = Lmm * 1e-3
        k_c, Zc_vv = viscothermal_propagation_simplified(f, r_ch)
        tan_kl = np.tan(k_c * Lm)
        Zin = Zc_vv * (Z_rad + 1j * Zc_vv * tan_kl) / (Zc_vv + 1j * Z_rad * tan_kl)
        Y_total += 1.0 / Zin

    cb = p.resolved_central_bore_mm()
    return {
        "f_hz": f,
        "mean_score": float(np.mean(np.abs(Y_total))),
        "central_bore_mm": float(cb),
        "central_bore_ratio_to_instrument": float(cb / p.instrument_bore_mm),
    }


# ----------------------------
# 3) CAD HELPERS
# ----------------------------

def curve_endpoints(curve) -> tuple[cq.Vector, cq.Vector]:
    if hasattr(curve, "startPoint") and hasattr(curve, "endPoint"):
        return curve.startPoint(), curve.endPoint()
    if hasattr(curve, "StartPoint") and hasattr(curve, "EndPoint"):
        return curve.StartPoint(), curve.EndPoint()
    raise TypeError(f"Unsupported curve type for endpoints: {type(curve)}")


def cylinder_between(p1: cq.Vector, p2: cq.Vector, radius_mm: float) -> cq.Solid:
    v = p2 - p1
    L = v.Length
    if L < 1e-6:
        raise ValueError("cylinder_between: endpoints too close")
    return cq.Solid.makeCylinder(radius_mm, L, pnt=p1, dir=v.normalized())


def make_safe_helix_curve(radius_mm: float, height_mm: float, target_length_mm: float,
                          tube_diam_mm: float, pitch_safety_mm: float):
    # turns from target length, clamp pitch to avoid self-intersection
    if target_length_mm <= height_mm:
        turns = 0.25
    else:
        turns = math.sqrt(max(0.0, target_length_mm**2 - height_mm**2)) / (2 * math.pi * radius_mm)
        turns = max(turns, 0.25)

    pitch = height_mm / max(turns, 1e-6)
    min_pitch = tube_diam_mm + pitch_safety_mm
    if pitch < min_pitch:
        turns = max(0.25, height_mm / min_pitch)
        warnings.warn("Helix turns clamped by min pitch constraint.")

    samples = int(max(180, turns * 95))
    pts = []
    for i in range(samples):
        t = i / (samples - 1)
        ang = 2 * math.pi * turns * t
        z = height_mm * t
        pts.append(cq.Vector(radius_mm * math.cos(ang), radius_mm * math.sin(ang), z))

    # Often returns an Edge (fine for sweep in many CadQuery builds)
    return cq.Workplane("XY").spline(pts).val()


def distribute_channel_radii(p: CapParams) -> list[float]:
    n = max(1, p.channel_count)
    r_min = p.helix_inner_diameter_mm / 2.0
    r_max = p.helix_outer_diameter_mm / 2.0

    tube_r = p.channel_inner_diameter_mm / 2.0
    safety = p.boolean_margin_mm

    r_min_safe = r_min + tube_r + safety
    r_max_safe = r_max - tube_r - safety

    if r_max_safe <= r_min_safe:
        raise ValueError("Helix annulus too tight for chosen channel diameter.")

    if n == 1:
        return [float((r_min_safe + r_max_safe) / 2.0)]
    return [float(r) for r in np.linspace(r_min_safe, r_max_safe, n)]


def check_fit_inside_cap(p: CapParams, cap_outer_radius_mm: float) -> None:
    """
    Ensure channels fit inside the cap's outer wall thickness, and don't collide with central bore.
    """
    tube_r = p.channel_inner_diameter_mm / 2.0
    r_bore = p.resolved_central_bore_mm() / 2.0
    r_helix_outer = p.helix_outer_diameter_mm / 2.0
    r_helix_inner = p.helix_inner_diameter_mm / 2.0

    req_outer = r_helix_outer + tube_r + p.min_outer_wall_mm + p.boolean_margin_mm
    if req_outer > cap_outer_radius_mm:
        raise ValueError(
            f"Channels would breach cap outer wall. Required radius {req_outer:.2f}mm > cap outer radius {cap_outer_radius_mm:.2f}mm. "
            "Reduce helix_outer_diameter_mm or channel diameter, or increase skirt thickness."
        )

    req_inner = r_bore + p.min_bore_wall_mm + tube_r + p.boolean_margin_mm
    if req_inner > r_helix_inner:
        raise ValueError(
            "Not enough room between central bore and helix inner diameter. "
            "Increase helix_inner_diameter_mm or reduce central_bore_ratio / tube diameter."
        )


# ----------------------------
# 4) BUILD CLIP-ON CAP
# ----------------------------

def build_clip_fingers(p: CapParams, bell_outer_r: float) -> cq.Solid:
    """
    Builds clip fingers attached to the skirt. Fingers are simple spring tabs with a small inward hook.
    They are modelled as solids that will be unioned with the cap body.
    """
    n = max(1, p.clip_count)
    # Attach radius: start at the inner wall of the skirt
    r_attach = bell_outer_r + p.cap_radial_clearance_mm
    z0 = 0.0  # rim plane
    z1 = -(min(p.skirt_drop_mm, p.clip_drop_mm))  # finger extends down

    # Finger body as a vertical plate tangent-ish to the ring, made by extruding a rectangle in X (radial) direction.
    # We'll create one finger near +X axis, then rotate copies.
    finger_len = abs(z1 - z0)
    w = p.clip_width_mm
    t = p.clip_thickness_mm

    # Small relief gap so it can flex over the bell
    relief = max(0.0, p.clip_relief_gap_mm)

    # Hook: small inward ledge at the bottom
    hook_d = p.clip_hook_depth_mm
    hook_h = p.clip_hook_height_mm

    # Make a finger in the YZ plane, then place at X = r_attach
    # Plate spans Y in [-w/2, +w/2], Z in [z1, z0]
    base_plate = (
        cq.Workplane("YZ")
        .rect(w, finger_len)
        .extrude(t)  # extrude along +X
        .translate((r_attach, 0, (z0 + z1) / 2.0))
    )

    # Carve a small relief on the inner face to reduce scratching/tightness
    # (simple cut by extruding from the inner face into the finger)
    relief_cut = (
        cq.Workplane("YZ")
        .rect(w, finger_len * 0.75)
        .extrude(relief)
        .translate((r_attach, 0, (z0 + z1) / 2.0))
    )
    finger = base_plate.cut(relief_cut)

    # Add hook as a small inward protrusion at bottom region
    # Hook block extends inward (negative X direction) from the finger inner face.
    hook = (
        cq.Workplane("YZ")
        .rect(w * 0.75, hook_h)
        .extrude(hook_d)
        .translate((r_attach - hook_d, 0, z1 + hook_h / 2.0))
    )
    finger = finger.union(hook)

    # Rotate copies around Z
    out = finger
    for k in range(1, n):
        ang = 360.0 * k / n
        out = out.union(finger.rotate((0, 0, 0), (0, 0, 1), ang))

    return out.val()


def build_mute_cap(p: CapParams) -> cq.Solid:
    bell_outer_r = p.bell_outer_diameter_mm() / 2.0
    cap_inner_r = p.cap_inner_diameter_mm() / 2.0
    cap_outer_r = cap_inner_r + p.skirt_thickness_mm

    # Main cap body: cylinder from z = -skirt_drop to z = +cap_height
    z_bottom = -p.skirt_drop_mm
    z_top = p.cap_height_above_rim_mm

    body = (
        cq.Workplane("XY")
        .circle(cap_outer_r)
        .extrude(z_top - z_bottom)
        .translate((0, 0, z_bottom))
    )

    # Cut inner opening for bell outer rim (minimal insertion)
    body = (
        body.faces(">Z").workplane(offset=-(z_top - 0.0))  # place at rim plane z=0
        .circle(cap_inner_r)
        .cutBlind(-(0.0 - z_bottom))  # cut down to bottom of skirt
    )

    # Ensure a thick top wall: cut internal dome/cavity later; here we keep the top solid.

    # Gasket groove on the underside near the inner opening (at rim plane z=0)
    # Groove is a ring pocket: radius around cap_inner_r + gasket_land
    groove_r0 = cap_inner_r + max(0.6, p.gasket_land_mm)
    groove_r1 = groove_r0 + p.gasket_groove_width_mm
    groove_depth = p.gasket_groove_depth_mm

    # Cut groove upward into the underside (z=0 plane is rim plane; groove sits just above it within cap)
    # We cut it in the region z in [0, +groove_depth]
    groove = (
        cq.Workplane("XY")
        .workplane(offset=0.0)
        .circle(groove_r1)
        .circle(groove_r0)
        .extrude(groove_depth)
    )
    body = body.cut(groove)

    # Central bore through the top (air out). This is your main “blow feel” control.
    cb_r = p.resolved_central_bore_mm() / 2.0
    body = (
        body.faces(">Z").workplane()
        .circle(cb_r)
        .cutThruAll()
    )

    # Top junction cavity: cylinder + lofted cone bottom, cut from inside top downwards
    cav_r = p.cavity_diameter_mm / 2.0
    cav_h = p.cavity_height_mm
    cone_h = min(p.cavity_cone_height_mm, cav_h)
    cyl_h = max(0.0, cav_h - cone_h)

    # cavity starts below top surface by top_wall_mm (leaving a lid thickness)
    cavity_z_top = z_top - p.top_wall_mm

    # cylindrical part
    cutters = cq.Workplane("XY")

    # cylinder cutter solid
    cyl_cutter = None
    if cyl_h > 0:
        cyl_cutter = (
            cq.Workplane("XY")
            .workplane(offset=cavity_z_top)
            .circle(cav_r)
            .extrude(-cyl_h)
        )

    # cone (loft) cutter solid
    cone_bottom_r = max(0.5, p.cavity_cone_bottom_radius_mm)
    z0 = cavity_z_top - cyl_h
    cone_cutter = (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .circle(cav_r)
        .workplane(offset=-cone_h)
        .circle(cone_bottom_r)
        .loft(combine=True)
    )

    if cyl_cutter is not None:
        body = body.cut(cyl_cutter)
    body = body.cut(cone_cutter)

    # Helix placement inside cap volume (below cavity, still above rim plane)
    # Put helix near top but keep clearance from cavity and top wall.
    z_helix_top = cavity_z_top - cav_h - 2.0
    # Ensure helix doesn't go below the rim plane (z=0)
    helix_h = min(p.helix_height_mm, z_helix_top - 2.0)
    z_helix_base = z_helix_top - helix_h

    # Fit checks inside constant-radius cap
    check_fit_inside_cap(p, cap_outer_r)

    radii = distribute_channel_radii(p)
    tube_r = p.channel_inner_diameter_mm / 2.0

    for i, r_helix in enumerate(radii):
        target_len = p.channel_lengths_mm[i % len(p.channel_lengths_mm)]

        curve = make_safe_helix_curve(
            radius_mm=r_helix,
            height_mm=helix_h,
            target_length_mm=target_len,
            tube_diam_mm=p.channel_inner_diameter_mm,
            pitch_safety_mm=p.helix_pitch_safety_mm,
        )
        curve_loc = curve.translate((0, 0, z_helix_base))

        # channel cut
        channel_cutter = cq.Workplane("YZ").circle(tube_r).sweep(curve_loc, isFrenet=True)
        body = body.cut(channel_cutter)

        p_start, p_end = curve_endpoints(curve_loc)

        # entry port: from cavity centre to channel end
        entry_r = p.port_diameter_mm / 2.0
        # Start from inside cavity (above its bottom), end at channel end
        p_entry0 = cq.Vector(0, 0, cavity_z_top - cav_h + 3.0)
        body = body.cut(cylinder_between(p_entry0, p_end, entry_r))

        # exit vent: from outside cap wall to channel start
        vent_r = p.outside_vent_diameter_mm / 2.0

        # radial direction from centre through p_start
        u = cq.Vector(p_start.x, p_start.y, 0)
        if u.Length < 1e-6:
            u = cq.Vector(1, 0, 0)
        u = u.normalized()

        # start point outside the cap skin
        p_vent0 = cq.Vector(
            u.x * (cap_outer_r + p.outside_vent_extra_reach_mm),
            u.y * (cap_outer_r + p.outside_vent_extra_reach_mm),
            p_start.z,
        )
        body = body.cut(cylinder_between(p_vent0, p_start, vent_r))

    # Add clip fingers as a union
    clips = build_clip_fingers(p, bell_outer_r)
    body = body.union(clips)

    return body.val()


# ----------------------------
# 5) MAIN
# ----------------------------

if __name__ == "__main__":
    params = CapParams(
        instrument_bore_mm=11.73,
        bell_inner_diameter_mm=123.0,

        # If you can measure the bell outer diameter at the rim, set bell_rim_wall_thickness_mm accordingly
        bell_rim_wall_thickness_mm=0.9,

        # Start conservative for reliability
        channel_count=2,
        channel_inner_diameter_mm=5.5,
        channel_lengths_mm=[580.0, 730.0],

        # Clip defaults: 3 clips
        clip_count=3,
    )

    print("Generating clip-on cap geometry (v6)…")
    cap = build_mute_cap(params)

    print(f"Exporting: {params.export_step} and {params.export_stl}")
    cq.exporters.export(cap, params.export_step)
    cq.exporters.export(cap, params.export_stl)

    proxy = acoustic_proxy(params)
    print(f"\nAcoustic proxy mean score: {proxy['mean_score']:.3e}")
    print(f"Central bore: {proxy['central_bore_mm']:.2f} mm "
          f"({proxy['central_bore_ratio_to_instrument']*100:.1f}% of instrument bore)")
    print("Done.")
