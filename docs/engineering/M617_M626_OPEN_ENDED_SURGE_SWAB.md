# M617–M626 — open-ended steady laminar surge / swab (`m617.surge_swab_open_end`)

Status: **IMPLEMENTED — PARTIALLY QUALIFIED** (SCREENING). It is qualified against analytical limits and
synthetic cross-checks only. **Not validated against open-ended measurements** (none are lawfully available, see
`sources/M609_M616_SOURCE_AND_RIGHTS_REGISTER.md` §4). NOT APPROVED; `OWNER_APPROVALS` stays empty.
UNSIGNED; NOT FIELD-ACCEPTED.

`m420.surge_swab` (closed-end, Burkhardt effective velocity in the M416 slot model) is **unchanged and not
relabelled**: its `pipe_end = open` still returns NOT ASSESSED. The new method has its own ID, version, module
(`core/surge_swab_open_end.py`), W13 button ("📉 Surge/Swab HB (open-end)") and history-replay adapter.

## M617 Source

He, Tang, Xiong & Wang 2016, J. Pet. Sci. Eng. 145:464–472, DOI 10.1016/j.petrol.2016.05.039, §2 Eqs (1)–(10)
for the physics and §3 Eqs (13)–(16) for the laminar check. The full text was read (M609 register S1). The
paper's sign convention lives in Fig. 1, which was not read, so the model is re-derived in an explicit fixed frame.

## M618 Specification (re-derived; module docstring is the normative text)

| Item | Statement |
|---|---|
| Frame and signs | z up; surge = pipe running in at speed v_p (pipe velocity −v_p); G = −dp/dz > 0. Flow rates are positive upward (opposite to the pipe motion). Swab is the mirror image (same gradient magnitude, opposite sign) |
| Momentum | annulus τ(r) = C/r − G r/2, with C free; bore τ(r) = −G r/2 |
| Rheology | du/dr = sign(τ)((\|τ\| − τ0)/K)^(1/n) for \|τ\| > τ0, else 0. The plug can sit in the gap or ride on the moving pipe; no plug position is assumed |
| Annulus | u(a) = −v_p, u(b) = 0 → F(C) = −v_p + ∫du/dr dr = 0 (F non-decreasing in C). Q_an = π a² v_p − π ∫ r² (du/dr) dr |
| Bore | u(c) = −v_p, plug radius 2τ0/G. Q_bore = −π c² v_p + π ∫_{r1}^{c} r² ((G r/2 − τ0)/K)^(1/n) dr |
| Balance | Q_bore(G) + Q_an(G) = π(a² − c²) v_p. Increasing in G, negative at G = 0 → unique G |
| Numerics | Gauss–Legendre (24 panels × 16 nodes) split at τ = 0 and \|τ\| = τ0. Illinois regula falsi with a bisection step every fourth iteration; relative tolerance 1e-13 |
| Laminar check | He Eqs 13–16 (Madlener-form generalised Re; Kozicki A_a = 0.5, B_a = 1, stated for K_d > 0.3; A_p = 0.25, B_p = 0.75). Annulus v = Q_an/A_an + κ v_p; bore v = Q_bore/A_bore + v_p (relative to the moving wall, a DrillMaster choice stated here). Both Re must be below the **declared** limit (no default) |
| Outputs | surge / swab pressure and gradient, displaced / annulus / bore rate, annulus share (it can be **negative**: wall drag can carry the annular fluid down while the bore takes more than the displaced volume), mass-balance residual, both Re, K_d, κ; EMW only with a declared TVD |
| Gates | missing → NOT ASSESSED; pipe ID 0 → NOT ASSESSED (closed string → M420); n ∉ [0.1, 1] → NOT ASSESSED; K_d ≤ 0.3 → NOT ASSESSED; Re ≥ declared limit → NOT ASSESSED. Non-finite, negative or inconsistent geometry → refused |

Limits (also in the catalogue entry and the label): one uniform concentric section; **free bore** (no bit-nozzle,
float or BHA loss; a restricted bore moves the true value towards the closed-end value); steady, laminar,
isothermal, incompressible; no eccentricity, rotation, tool joints, pressure waves, compressibility or pipe
elasticity.

## M619–M622 Qualification (independent expected values)

| Check | Reference (never the engine) | Result |
|---|---|---|
| Newtonian open-end (4 geometries) | closed form in the test / benchmark | rel ≤ 1.5e-13 |
| Newtonian closed-end limit (2) | same closed form, closed end | rel ≤ 1.7e-14 |
| Bore: power law / Bingham | Poiseuille power-law formula; Buckingham–Reiner | rel ≤ 1e-12 |
| Stationary-wall annulus | M538 exact solver (cross-engine) | rel ≤ 1.4e-12 |
| HB open-end (3 fluids) | brute-force solver in the test (trapezoid, Q from the profile, plain bisection) | rel ≤ 2e-4 (discretisation of the reference) |
| Clinging factor κ | Newtonian Couette mean velocity | rel ≤ 1e-12 |
| Re | reduces to ρvD/μ for a Newtonian pipe | rel ≤ 1e-12 |
| Invariants on He 2016 Tables 1–2 inputs (4 strings × 8 YPL fluids, v_p 0.25 / 2 m/s) | mass balance, open ≤ closed, monotone in v_p | 32/32 (no output values exist in the paper) |
| Bore locked by the yield stress | c < 2τ0/G_closed ⇒ exactly the closed-end gradient | rel ≤ 1e-9 |

Benchmark: `tools/quality/benchmark_m617_open_end_surge.py` → 10/10
(`docs/mission-reports/m601-m700-evidence/m622_benchmark_m617.txt`).
Tests: `tests/test_m617_open_end_surge.py`. Mutation: 14 `OE-*` mutants in `tools/quality/mutation_m601_m700.py`,
14/14 killed (`m623_mutation_m601_m700.txt`).

## M623–M626 Workflow

W13 → "📉 Surge/Swab HB (open-end)" → generic declared-input dialog (nothing defaulted; empty = NOT ENTERED)
→ Evaluate → Save as calculation case (inputs SHA-256 in the record) → Calculation History → Recalculate = MATCH.
If the stored inputs are tampered with, the replay raises `IntegrityError`. Covered by
`test_w13_open_end_dialog_runs_saves_and_replays`.

## What would raise the status

A lawful, tabulated open-ended surge dataset (geometry, rheology, v_p, measured Δp) for comparison; owner review
of the declared-laminar-limit policy; a bore-restriction (nozzle / float) extension with its own source.
