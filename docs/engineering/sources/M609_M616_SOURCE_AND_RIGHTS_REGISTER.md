# M609–M616 — literature recovery, source and rights register

Status: research record. Nothing in this file approves a method, and no owner gate (P1–P19) is changed.
`OWNER_APPROVALS` stays empty. Reading date: 2026-11-29 (date corrected in M627: first written as 2026-10-13,
the session-context date; the sandbox clock and commit `7f6e321` read 2026-11-29). No paper text, figure or table is copied into the code;
the equations are restated in DrillMaster notation, and every implementation is re-derived from first principles
and then checked against these sources.

Classification scale (unchanged from M528/M529): FULL TEXT / ABSTRACT ONLY / EQUATIONS / DATA /
IMPLEMENTABLE NARROW SCOPE / BLOCKED.

## 1. Register

| # | Source | Access / rights | What was read | Classification | Use in M601–M700 |
|---|---|---|---|---|---|
| S1 | He S., Tang M., Xiong J., Wang W. (2016) "A numerical model to predict surge and swab pressures for yield power law fluid in concentric annuli with open-ended pipe", J. Pet. Sci. Eng. 145:464–472, DOI 10.1016/j.petrol.2016.05.039 | Elsevier publisher page, marked "Complimentary access" (free to read; **not** an open licence — all rights reserved). Equations and methods are facts and can be re-derived; text and figures are not copied | Highlights, abstract, nomenclature, §1, **§2 Theory, Eqs (1)–(10)**, §3 regression Eqs (11)–(19), §4 validation, Tables 1–2, §5 parametric study | **FULL TEXT → EQUATIONS; IMPLEMENTABLE NARROW SCOPE** (concentric, laminar, steady, YPL/HB, open-ended, free surfaces at the top of bore and annulus, no bit-nozzle loss) | Basis for the separate method `m617.surge_swab_open_end` (M617–M626). The M528 "ABSTRACT ONLY — BLOCKED" entry is **superseded** (see §3) |
| S2 | Mohammad A., Belayneh M. (2023) Appl. Sci. 13(23):12867, DOI 10.3390/app132312867 | MDPI open access (open-access badge seen). The licence line was not present in the fetched HTML, so it stays **UNCONFIRMED** | Abstract, §1 (re-read); the M528 defect list still applies | EQUATIONS (empirical, calibrated β*) — **moving cylinder in a closed annulus, no bore/annulus flow split** | Not used. Kept separate from open-ended scope. Not a validation source for S1 (different physics) |
| S3 | Öner Erge, MSc thesis, METU 2016, "Modeling of surge and swab pressure of yield power law fluids" | Open repository PDF (M528 record) | M528 record (not re-read this mission) | FULL TEXT, **closed-end** | Not used for the open-ended method. Different person from Oney Erge (S5/S6) |
| S4 | Krishna S., Weiskirchner S., Ravi K., Prohaska-Marchried M. (2025) "Semi-analytical modeling and physical insights into eccentric annular flow of Herschel–Bulkley fluids", Eur. Phys. J. Plus 140:1115, DOI 10.1140/epjp/s13360-025-07054-w | **CC BY 4.0, confirmed** from the article's "Rights and permissions" block (received 25 Sep 2025, accepted 9 Nov 2025, published 19 Nov 2025) | Full text, including §2 derivation (Eqs 7–14), §4 validation, §5 limitations, data-availability statement, **Appendix 1 (worked example + Mathematica code)**, reference list | FULL TEXT; EQUATIONS present but **DEFECTIVE** (see §2); DATA: the in-house measurements are shown in figures only ("datasets … included in the article") | **Not adopted** as an engine. Reproduced and audited (§2; executable in `tests/test_m609_krishna_audit.py`). Its rig description and its use of Erge et al. 2015 (JNGSE 26:1119) and Ytrehus et al. 2018 (OMAE2018-77832) data are recorded as leads |
| S5 | Erge O. et al. (2015) J. Pet. Sci. Eng. 128:128–139, DOI 10.1016/j.petrol.2015.02.007 | Paywalled | M526/M527 bibliographic record | Bibliographic only | M647–M654 (Erge verification). Distinct from S6 |
| S6 | Erge O., Ozbayoglu E.M., Miska S., Yu M., Takach N., Saasen A., May R. (2015) "The effects of drillstring-eccentricity, -rotation, and -buckling configurations on annular frictional pressure losses while circulating yield-power-law fluids", SPE Drill. Complet. 30(3):257–271, DOI 10.2118/167950-PA (conference version SPE-167950-MS, IADC/SPE Drilling Conference, Fort Worth, 4–6 March 2014) | Paywalled (SPE/OnePetro) | Bibliographic metadata confirmed by three independent citing works (ASME J. Energy Resour. Technol. 142(12):123001; a coiled-tubing buckling paper; a cuttings-transport review) | Bibliographic only | M647–M654. **Distinct paper from S5** (journal, volume, pages and DOI differ); the M526/M527 correction stands |
| S7 | Erge O., Karimi Vajargah A., Ozbayoglu M.E., van Oort E. (2015) "Frictional pressure loss of drilling fluids in a fully eccentric annulus", J. Nat. Gas Sci. Eng. 26:1119–1129, DOI 10.1016/j.jngse.2015.07.030 | Paywalled | Seen as Krishna ref. [14] | Bibliographic only | Lead for an eccentric dataset (M627). Not accessible here |
| S8 | Torsvik A. et al. (2026) ASME OMAE2026-181498, DOI 10.1115/omae2026-181498 | Earlier sessions found a SINTEF listing; in this session the SINTEF search page **failed to fetch** and a web search did not return the record | Nothing beyond the earlier listing | **ABSTRACT ONLY / NOT READ** (the earlier "NOT FOUND" stays withdrawn: the paper exists) | Not used. Rotation (M637–M646) cannot draw on it until the full text is lawfully available |
| S9 | Iyoho A.W., Azar J.J. (1981) SPE 9447-PA (eccentric gap function) | Paywalled; only seen as used in S4 Eq 14 | Gap formula h(θ) as restated in S4 | EQUATIONS (geometry only; elementary and independently derivable) | The gap h(θ) is elementary geometry and is re-derived in M627 |
| S10 | Piercy N.A.V., Hooper M.S., Winny H.F. (1933) Phil. Mag. 15:647–676, DOI 10.1080/14786443309462212 | Historical journal (exact Newtonian eccentric-annulus solution) | Seen as Krishna ref. [16] | Bibliographic only | The Newtonian eccentric-annulus flow-rate series is classical; M627 uses it only as an independent limit after it is re-derived |

## 2. Krishna et al. 2025 — reproduction and audit of the M529 concerns

The reproduction is a pure function of the paper's equations and is run as a test
(`tests/test_m609_krishna_audit.py`). The four M529 concerns and the new findings:

| # | Concern / finding | Evidence | Verdict |
|---|---|---|---|
| K1 | **No plug (unsheared) zone.** Eq 9 is integrated once across the whole gap with a single branch τ = τo + K(du/dy)^n, which is valid only where du/dy ≥ 0. No yield surface, no sign change of the shear stress and no unyielded core are treated anywhere in §2 or Appendix 1 | §2, Appendix 1 | **CONFIRMED.** For a yield-stress fluid between two no-slip walls the shear stress changes sign inside the gap, so a single-branch law cannot hold over the whole gap |
| K2 | **Binomial expansion.** The series in Eq 11 has coefficients n, n(n+1)/2, n(n+1)(n+2)/6 with alternating signs. These are the coefficients of **(1+x)^(−n)**, not of the (1+x)^(1/n) that Eq 10 requires. The truncation after the 3rd-order term is justified only by a claim that higher terms "vary only after the fourth decimal"; no convergence condition (|x| < 1, x = (dp/dx)·y/(C1−τo)) is stated or checked | Eq 10 vs Eq 11; test `test_series_is_expansion_of_minus_n_not_one_over_n` | **CONFIRMED and worse than M529 assumed:** the expansion is of the wrong function. For n = 1 the exact factor is (1+x)¹, but Eq 11 expands (1+x)⁻¹ |
| K3 | **Cartesian slot velocity weighted with 2πy.** Eq 12 integrates the Cartesian profile u(y) with the cylindrical area element 2πy dy, with y measured from the inner wall and not from the axis. Eq 13 therefore does not represent the area of an annulus | Eq 12–13 | **CONFIRMED.** In the concentric Newtonian limit (e = 0, n = 1, τo = 0), Eq 13 differs from the exact Lamb annulus solution by factors of **0.237, 0.628 and 1.385** for (r1, r2) = (35, 45), (25, 50) and (12.7, 100) mm. The model does not contain the exact limit |
| K4 | **θ handling.** Appendix 1 evaluates h(θ) at **one** user-chosen "eccentric angle" (θ = 0°, the widest gap: h = r2 − r1 + e) and substitutes this single h into Eq 13 with the full factor 2π. There is no integration or averaging of Q over θ ∈ [0, 2π) | Appendix 1 Steps 1–5 and the code (`theta = 0`) | **CONFIRMED.** The "eccentric" result is a single-gap evaluation; the answer depends on an arbitrary angle |
| K5 | **Worked example vs Eq 11 (new).** Appendix 1's C1 = 23.4791 and Qp = 0.002314 m³/s (K = 1.16, τo = 9.33, n = 0.35, e = 5.8 mm, r1 = 35 mm, r2 = 45 mm, dp/dx = 3000) are reproduced (23.47910, 0.0023151) **only** when the y³ term is divided by **2**, as in the Mathematica `U[...]` line (`h^3/2`). Eq 11 as printed divides by **3**, which gives C1 = 25.5102 and Qp = 0.006757 m³/s (2.9× larger) | Test `test_worked_example_needs_code_variant` | **NEW DEFECT:** the printed equation and the code used for the numbers disagree |
| K6 | **Momentum balance (new).** For n = 1, τo = 0 the Eq 11 profile must satisfy K·u″ = dp/dx (constant). The reproduced profile gives K·u″ = −667, −1350 and −3453 Pa/m at 0.2h, 0.5h and 0.8h for dp/dx = 1000 Pa/m | Test `test_profile_violates_momentum_in_newtonian_limit` | **NEW DEFECT** |
| K7 | Scope statement | §5: laminar only up to ≈ 500 s⁻¹ (≈ 1.25 m/s) for the tested fluids; no rotation, pulsation or temperature effects | Recorded |

**Decision (M609, carried into M627–M636):** Krishna et al. 2025 is **not** an acceptable basis for an eccentric
HB engine. A DrillMaster eccentric-annulus method must be a first-principles numerical solution (generalised
Newtonian momentum equation over the true eccentric cross-section) that contains the exact Newtonian
eccentric (Piercy-type) and concentric HB (M538) limits. Krishna's validation figures cannot serve as
independent data: the measured values are only in figures, and its model contains K2–K6.

## 3. He et al. 2016 — what the full text supplies, and its defects

Equations read (restated, DrillMaster notation; ΔPs/ΔL = G, the surge/swab gradient):

* Eq 1: the same G acts in the string bore and in the annulus (both connect a common bottom to free surfaces at the top).
* Eq 2: plug thickness 2τ0/G in the bore (radius) and in the annulus (r3 − r2); with τ = (G/2)(λ²/r − r) and
  λ² = r2·r3 this is exact for the cylindrical annulus, not a slot approximation.
* Eq 3: (1/r) d(r τ_rz)/dr = −G; Eq 4: the YPL law branch by branch (regions I, III, IV).
* Eqs 5–6: bore velocity and flow rate with the moving wall u(r_pi) = v_p and the plug radius r1 = 2τ0/G.
* Eqs 7–9: annular velocity in three regions with u1(r_h) = 0, u3(r_p) = v_p, plug matching, and Q_an as a double integral.
* Eq 10: Q_pi + Q_an = π(r_p² − r_pi²)·v_p (closed-end: π r_p² v_p = Q_an).
* §3 Eqs 13–18: effective velocities with the clinging factor κ(K_d), generalised Reynolds number (Madlener et al.
  2009 form with Kozicki geometric parameters; A_a ≈ 0.5, B_a ≈ 1 stated as valid within 3 % for K_d > 0.3;
  A_p = 0.25, B_p = 0.75), laminar f = 16/Re.

Checks done on the source:

* **κ(K_d)** in Eq 13 was checked against an independently derived Newtonian Couette mean velocity in a
  concentric annulus: identical to 1e-14 for K_d = 0.3, 0.5, 0.58, 0.79 and 0.95. This confirms both the
  formula and its reading.
* **Sign convention not reconstructed from the text.** Eqs 5–7 use the wall velocity +v_p, and Eq 10 equates the
  sum of the bore and annular flow rates to +A_steel·v_p. In a fixed frame the net fluid flux must be *opposite*
  to the pipe motion. The convention is presumably fixed in Fig. 1, which was not read (image only).
  DrillMaster therefore states its own convention explicitly and derives it from a fixed-frame mass balance
  (M617 specification). This is recorded as a source ambiguity and not as an error of the paper.
* **Internal inconsistency in §5:** "the plug zone thickness in OEP (0.016 m) is smaller than in CEP (0.013 m)":
  the numbers contradict the sentence. Recorded; no DrillMaster value depends on it.
* **Validation in S1 is internal only.** The regressions are compared with the authors' own numerical model,
  and the numerical model is not compared with any open-ended measurement. The comparison results exist
  only as figures (no tabulated values). Tables 1–2 give *inputs* (four pipes; 24 fluids; r_h = 0.0762 m;
  v_p = 0.25…2 m/s), which are facts and may be used as a synthetic test grid, not as expected values.

**Consequence for M617–M626:** an open-ended method can now be implemented from a full primary source. It must
be **SCREENING**, and its qualification can only be analytical/synthetic: exact Newtonian closed form,
power-law and Bingham bore limits, the closed-end limit, symmetry and mass balance. Validation against
open-ended measurements stays **BLOCKED**: no lawful open-ended dataset is available (Burkhardt 1961, Clark &
Fontenot 1974 and Wolski et al. 2014 are cited by S1 but not accessible here). The M528 decision "BLOCKED for
formulas" is withdrawn; "BLOCKED for experimental validation" remains.

## 4. Minimum evidence to unblock the remaining items

| Item | Blocked because | Minimum evidence to unblock |
|---|---|---|
| Open-ended surge — experimental validation | No lawful open-ended dataset | Tabulated open-ended surge measurements (geometry, rheology, v_p, Δp) with a licence that permits test use |
| Eccentric HB — data validation | Only figure data (S4) or paywalled datasets (S7) | Tabulated eccentric-annulus Δp–Q data with rheology and geometry under a permissive licence |
| Rotation (M637–M646) | S8 not read; S6 paywalled; S4 excludes rotation | Full text of a rotation model with complete equations, plus a dataset |
| Erge verification (M647–M654) | S5, S6 paywalled | Lawful full text of S5 and S6 |

## §5 M627 / M637 addendum (2026-11-29)

- **M627 implemented** the eccentric HB engine as `m627.hb_annulus_eccentric` (SCREENING), first-principles and
  numerical, with Krishna 2025 still NOT ADOPTED. See `../M627_M636_HB_ECCENTRIC_ANNULUS.md`.
- **New M627 validation lead (not a source):** Kelessidis et al., Elsevier journal article (author copy on a TUC
  server, Elsevier copyright, not open licence). It reports bentonite–water HB loop data for concentric and 100 %
  eccentric annuli; the 100 % eccentric data are 55–70 % of the concentric loss. Known only from a search snippet:
  not read in full, data in figures, and E = 1 is outside the M627 qualified range (E ≤ 0.95). It is NOT used.
  - Unblock: read the full text, confirm data rights, and obtain tabulated values (no digitising).
- **M637 rotation** stays NOT IMPLEMENTED. See `../M637_M646_PIPE_ROTATION_RESEARCH_AND_BLOCKER.md`. New snippet-only
  lead: Kulkarni, AADE-17-NTCE-097 (AADE copyright, correlation), not read.
- **M647 (EP-2):** S7, "Erge JNGSE 26", is Erge, Karimi Vajargah, Ozbayoglu & van Oort, *Frictional pressure loss
  of drilling fluids in a fully eccentric annulus*, J. Nat. Gas Sci. Eng. 26 (2015) 1119–1129, DOI
  10.1016/j.jngse.2015.07.030 (Crossref; Elsevier, paywalled, not read). See
  `M647_M654_ERGE_BIBLIOGRAPHY_AND_CORRELATION_AUDIT.md`.
