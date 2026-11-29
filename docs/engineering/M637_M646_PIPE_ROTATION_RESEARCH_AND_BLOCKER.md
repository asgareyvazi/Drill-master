# M637–M646 — drill-pipe rotation in annular hydraulics: research record and blocker

Status: **NOT IMPLEMENTED — BLOCKED BY LICENSE OR DATA RIGHTS** (no lawful source with full equations *and*
measured data has been read). Nothing in this file approves a method. No owner gate (P1–P19) is changed, and
`OWNER_APPROVALS` stays empty.

Rule applied: rotation is implemented only from a fully read source that gives the full equations and validation
data (the M601–M700 mission rule and the standing "never implement from an abstract, snippet or secondary source").
Neither condition is met, so no rotation input exists in any engine. `tests/test_m637_rotation_blocked.py` guards
this: m416, m538, m617 and m627 refuse a rotation input, and their catalogue limits state "no rotation".

## M637 What the physics requires (why a quick model would be wrong)

| Regime | Mechanism | Sign of the rotation effect on axial pressure loss |
|---|---|---|
| Laminar, concentric, no inertia (helical Couette–Poiseuille flow of a generalised-Newtonian fluid) | Rotation adds azimuthal shear, which lowers the apparent viscosity of a shear-thinning fluid | **decrease**; exactly zero for a Newtonian fluid |
| Laminar, eccentric, with inertia | Secondary (cross-sectional) flow and Taylor-type vortices redistribute the flow towards the narrow gap | **increase**, growing with rpm and eccentricity |
| Transitional / turbulent | Rotation-modified turbulence and earlier transition | mostly increase; strongly geometry-dependent |

The first row follows from first principles. On its own, though, it gives the *wrong sign* for the case drilling
engineers care about most: rotating pipe lying eccentric in a deviated hole.

- Search snippets, which are NOT sources and were used only to frame this blocker, describe flow-loop data in which
  rotation raises the pressure drop in a fully eccentric annulus (Ytrehus OMAE2018-77832 abstract).
- A correlation paper (Kulkarni, AADE-17-NTCE-097) reports a decrease at low flow and an increase at high flow.

A laminar-concentric rotation term in DrillMaster would therefore under-predict ECD while rotating. It is not
implemented as a "screening" method either, because its error would point in the unsafe direction.

## M638–M642 Source search (this session; nothing adopted)

| Lead | What it is | Status | Why it does not unblock |
|---|---|---|---|
| Torsvik et al. 2026, ASME OMAE2026-181498, DOI 10.1115/omae2026-181498 | eccentric HB with rotation (via SINTEF) | NOT READ (fetch failed; see the M609 register) | full text and data not available |
| Erge et al. 2015, SPE D&C 30(3) 257–271, 10.2118/167950-PA; Erge et al. JPSE 128 (2015) 128–139, 10.1016/j.petrol.2015.02.007 | eccentric, rotating, buckled pipe; HB | paywalled (M609 S5/S6) | not read |
| Ytrehus et al., OMAE2018-77832 | 10 m loop, 100/50 mm, fully eccentric, with rotation | abstract-level lead (from a Krishna 2025 citation) | not read; data rights unknown |
| Kulkarni, AADE-17-NTCE-097 | rotation and eccentricity correlations with well data | search snippet only; AADE copyright | a correlation, not a first-principles model; not read; rights not cleared |
| Kelessidis et al. (Elsevier; author copy on a TUC server) | concentric and 100 %-eccentric HB loop data, **no rotation** | search snippet only | no rotation; data in figures; E = 1 is outside the M627 range. Recorded as an M627 validation lead (M609 register §5) |
| Krishna et al. 2025 (CC BY 4.0) | eccentric HB, semi-analytical | read in M609; NOT ADOPTED (K1–K7) | no rotation model |

## M643–M646 Delivered independent work

1. Every hydraulics engine stays explicitly rotation-free, and this is now under test (`test_m637_rotation_blocked.py`).
2. The M627 engine is structured so that rotation could be added later as a second velocity component without
   touching M538 or M416. That would add an azimuthal momentum equation in bipolar coordinates and use the
   generalised shear rate √(γ̇_axial² + γ̇_azimuthal²) in the viscosity. It would cover laminar, inertia-free flow
   only, so it would still miss the secondary-flow increase above, and is **not** implemented.
3. This record and its unblock list.

## Minimum evidence to unblock

All of the following are needed:
- A fully read source with the complete governing equations for eccentric annular flow with rotation, including the
  inertial or secondary-flow terms, or a validated correlation with its stated range.
- Lawful measured data (rheology fit, geometry, eccentricity, rpm, flow rate, pressure gradient) covering at least
  one rotating eccentric case. Candidates: Torsvik OMAE2026 or Ytrehus OMAE2018 datasets with confirmed rights, or
  owner-supplied loop or field data.
- An owner decision on the range in which a rotation correction may be shown (P-gate), plus review of the method
  dossier.
