# M627–M636 — Herschel-Bulkley eccentric annulus, laminar, numerical (`m627.hb_annulus_eccentric`)

Status: **IMPLEMENTED — PARTIALLY QUALIFIED** (SCREENING). It is qualified against analytical limits, a
cross-engine limit (M538), a manufactured field and convergence studies only. **Not validated against eccentric
measurements**: none are lawfully available here (see `sources/M609_M616_SOURCE_AND_RIGHTS_REGISTER.md` §2 and §4).
NOT APPROVED; `OWNER_APPROVALS` stays empty. UNSIGNED; NOT FIELD-ACCEPTED.

`m416` (`core/hydraulics_hb_slot.py`, slot model) and `m538.hb_annulus_exact` (exact concentric) are **unchanged**.
The new method has its own ID, version, module (`core/hydraulics_hb_eccentric.py`), W13 button
("🧮 HB Annulus eccentric (laminar)"), dialog (`hb_eccentric_annulus_dialog`), history-replay adapter and catalogue
entry (method 70; the 55 capability domains are counted separately).

## M627 Derivation (normative text: module docstring)

| Item | Statement |
|---|---|
| Physics | steady, fully developed, isothermal, incompressible laminar axial flow; both walls stationary; no rotation |
| Momentum | ∇·(μ(γ̇) ∇u) = −G, G = −dp/dz > 0; γ̇ = \|∇u\| |
| Rheology | HB with Papanastasiou regularisation: μ = K γ̇^(n−1) + τ0 (1 − e^(−mγ̇))/γ̇, m = M_REG/γ̇_ref, M_REG = 1e3, γ̇_ref = 8V/Dh, γ̇ floored at 1e-9 γ̇_ref |
| Geometry | bipolar coordinates (ξ, η), foci ±c; F = (R2² − R1² + e²)/(2e), c = √(F² − R2²); outer wall ξ_o = asinh(c/R2), inner wall ξ_i = asinh(c/R1); scale factor h = c/(cosh ξ − cos η); narrow gap at η = π |
| Transformed equation | ∂ξ(μ ∂ξu) + ∂η(μ ∂ηu) = −G h² (conformal map); γ̇ = √(u_ξ² + u_η²)/h |
| Boundary conditions | u = 0 on both walls; ∂ηu = 0 at η = 0, π (half domain) |
| Flow rate | Q = 2 ∫∫ u h² dξ dη |
| Laminar check | as M538: Re_G = 12ρV²/τ_w, τ_w = G·Dh/4 from the **eccentric** G; Re1 = 3250 − 1150 n′ (Founargiotakis 2008), n′ from M538 at the same flow (stated approximation). Re_G ≥ Re1 → NOT ASSESSED |

The formulation follows the standard bipolar-coordinate treatment of eccentric annuli (method references only:
Haciislamoglu & Langlinais 1990; Escudier et al. 2002). Nothing is copied. Every equation above was derived and
checked here, and the tests and benchmark check each one against independent values.

## M628 Krishna et al. 2025 reproduction

This was done in M609 (register §2, `tests/test_m609_krishna_audit.py`, findings K1–K7). The paper is **NOT
ADOPTED**. Its eccentric results exist only as figures, so a numerical comparison with this engine is impossible
without digitising (which is not done: no invented data). Krishna's cited validation leads (Leoben loop; Erge JNGSE
26; Ytrehus OMAE2018-77832) are recorded as unblock evidence; none of them has been read in full.

## M629 Numerical method

- Finite volumes on a uniform (ξ, η) grid, vertex-centred in ξ and cell-centred in η.
- `face_shear_rates` evaluates γ̇ and μ directly on each face. For a frozen μ, a block-tridiagonal (η-block) direct
  elimination solves the system exactly.
- Q is imposed inside the Picard loop. For a frozen μ, u is linear in G, so the solver uses G = 1 and then rescales
  G = Q/Q(1). No outer root search is needed.
- Anderson mixing (depth 5) accelerates the Picard map. Plain relaxed Picard is 5–10× slower at high Bingham
  numbers and gives the same G to about 1e-9 (measured).
- Convergence requires a relative change in G ≤ 1e-7 and a velocity change < 1e-8. If either is not reached within
  800 iterations, the result is **NOT ASSESSED**, never a number.
- Two grids are used: 32×96 and 48×144 (ratio 1.5). Richardson extrapolation assumes second order.
  - **Reported error estimate** = \|G_fine − G_extrapolated\|/G, i.e. the estimated error of the *fine* grid.
  - It is a conservative bound for the extrapolated value that is shown (M631). Above 2e-2 the result is NOT ASSESSED.
- Bingham number Bn = τ0/(K γ̇_ref^n). Above 30 the result is **NOT ASSESSED** (plug-dominated flow; the first
  non-convergence in the sweep appeared at Bn ≈ 45). Typical muds sit at Bn ≈ 1–5.
- Qualified ranges:
  - 0.01 ≤ E ≤ 0.95. E = 0 is sent to M538.
  - 0.2 ≤ κ ≤ 0.9.
  - 0.2 ≤ n ≤ 1. n = 0.1 was dropped after the sweep showed stagnation there.

## M630 Limiting cases (independent expected values)

| Check | Reference | Result |
|---|---|---|
| Newtonian, E = 0.3/0.6/0.9 (8.5 × 5 in) and E = 0.6, 0.95 (other geometries) | exact eccentric series (Piercy, Hooper & Winny 1933), coded in the test and benchmark | ≤ 9.4e-7 (tolerance 1e-5) |
| Series → Lamb concentric as E → 0 | closed form | 1e-6 |
| E = 0.01 HB / PL / Bingham | M538 exact concentric (cross-engine) | 6.2e-5 / 9.4e-5 / 2.6e-4 (tolerance 5e-4; the O(E²) effect is about 1e-4) |
| Power law G(8Q)/G(Q) | 8^n exactly | < 1e-13 |
| Narrow gap (κ = 0.97, E = 0.5) HB | closed-form HB slot flow integrated around the true gap (lubrication) | 4.0e-4 (tolerance 1e-2) |
| Face shear rates, E = 0.3/0.9 | manufactured u = x² + y², \|∇u\| = 2r exactly | < 5e-3 on both face families |
| Bipolar geometry | circles reproduced, centre offset = e | 1e-14 / 1e-12 |

## M631 Convergence and regularisation studies

- **Error estimate versus true error (Newtonian):** the true error of the extrapolated value is 100–1000× smaller
  than the reported estimate. Examples: κ = 0.2, E = 0.95 gives 2.3e-5 against an estimate of 1.0e-2; κ = 0.59,
  E = 0.5 gives 6.9e-7 against 6.9e-4.
- **Three grids for strongly plastic fluids:** the 32/48 extrapolation was compared with the 48/72 one.
  - At n = 0.1 with a high yield stress (measured before n = 0.1 was excluded), the observed order fell to 1.1–1.7.
    The 32/48 versus 48/72 difference (3.7e-3, 6.5e-4) stayed below the reported estimate (8.0e-3, 5.6e-3).
  - Benchmark case G1 (n = 0.2, E = 0.95, τ0 = 7.18 Pa) repeats the check: order 2.05, difference 5.0e-5 against an
    estimate of 2.5e-3.
- **Regularisation:** at E = 0.5 with a typical HB mud, M_REG = 1e2 / 1e3 / 1e4 gives G = 377.882 / 378.110 /
  378.124 Pa/m. The declared value is within 3.6e-5 of the 1e4 value (benchmark R1). The regularisation error is
  *not* included in the reported estimate.
- **Range sweep** (`m601-m700-evidence/m632_qualification_sweep.txt`): 486 synthetic cases.
  - Inputs: three geometries (κ 0.20/0.59/0.90) × E 0.01/0.5/0.95 × n 0.2/0.5/1 × τ0 0/3/15 lbf/100ft² × K
    0.05/0.3/1.5 × 100/600 gpm.
  - 48 cases were refused by the Bingham gate and **5 by non-convergence**. Four of those five are at E = 0.01 (use
    M538 there) and four have n = 0.2 with a strong yield stress.
  - All other cases were computed or refused as turbulent.
  - The worst reported estimate among computed cases was 1.8e-2, which is below the 2e-2 limit. The slowest single
    evaluation took 8.8 s (2 CPUs).

## M632–M634 Benchmark, workflow, tests and mutation

- Benchmark: `tools/quality/benchmark_m627_hb_eccentric.py` covers N1–N4, X1–X3, P1, L1, R1 and G1. Result in
  `m601-m700-evidence/m632_benchmark_m627.txt`.
- Workflow:
  - W13 button → `EngineeringServiceDialog` with every input empty (nothing is defaulted) → evaluate.
  - Result: friction loss, M538 concentric reference and the eccentric/concentric ratio, error estimate, Re_G/Re1,
    Bn, and the regularisation warning.
  - Save as a calculation case (inputs SHA-256), then replay from Calculation History (MATCH). Tampered inputs fail
    with `IntegrityError`.
- Tests: `tests/test_m627_hb_eccentric.py`. Mutation: `tools/quality/mutation_m601_m700.py` adds the 15 `EC-*`
  mutants. Result in `m601-m700-evidence/m634_mutation_m601_m700.txt`.
  - The first run left `EC-shear-cross-term` SURVIVED. The tests were extended with the manufactured-field test;
    the mutant was not weakened.

## M635 Limits (stated in the label, catalogue and results)

- Laminar only.
  - The mean-shear Re_G check does not capture early local transition on the wide side of a strongly eccentric
    annulus.
  - No transitional or turbulent eccentric model.
- Stationary inner pipe: no rotation (M637–M646) and no axial pipe movement.
- Smooth, uniform section: no tool joints, cuttings beds, washouts or temperature/pressure effects on rheology.
- The yield surface is regularised. Plug boundaries are approximate and are not reported.
- At NO FLOW the yield onset is not reported.
- Non-convergence is possible inside the declared range (about 1 % of the sweep). It is always shown as NOT ASSESSED.
- The approximate n′ comes from the concentric solution.
- Not API RP 13D.

## M636 What would raise the status

Any of the following:
- lawful measured eccentric-annulus pressure-loss data with rheology, geometry, eccentricity and flow (for example
  the Ytrehus OMAE2018-77832 or Erge JNGSE 26 datasets if their rights are confirmed and the full text is read);
- an independent eccentric HB code result on the same inputs;
- owner review of the method dossier.

Until then the method stays SCREENING and NOT APPROVED.
