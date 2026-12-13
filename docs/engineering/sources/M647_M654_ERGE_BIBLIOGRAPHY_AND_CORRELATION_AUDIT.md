# M647–M654 — Erge bibliography verification and transcription audit

Status: research record. The **M416 coefficients, numbers, method version and replay are unchanged**, and Erge 2015
stays **NOT VERIFIED** against a primary paper. Corrections are made only through the proposals in §4, which need
an owner decision. No owner gate (P1–P19) is changed; `OWNER_APPROVALS` stays empty.

## §1 Verified bibliography

Metadata comes from Crossref (`api.crossref.org/works/<DOI>`, publisher-deposited metadata), fetched on 2026-11-29.
It supersedes the bibliography in M526 ("exact title to be confirmed from the publisher").

| ID | Authors | Title | Venue | DOI | Access / licence |
|---|---|---|---|---|---|
| E1 | Erge, Ozbayoglu, Miska, Yu, Takach, Saasen, May | The Effects of Drillstring-Eccentricity, -Rotation, and -Buckling Configurations on Annular Frictional Pressure Losses While Circulating Yield-Power-Law Fluids | SPE Drilling & Completion 30(3) 257–271 (online 2015-09-09) | 10.2118/167950-PA | paywalled (SPE); abstract deposited at Crossref |
| E1c | same authors | The Effects of Drillstring Eccentricity, Rotation and Buckling Configurations on Annular Frictional Pressure Losses While Circulating Yield Power Law Fluids | IADC/SPE Drilling Conference, Fort Worth, 2014-03-04 (SPE-167950-MS) | 10.2118/167950-MS | paywalled; conference version of E1 |
| E2 | Erge, Ozbayoglu, Miska, Yu, Takach, Saasen, May | Laminar to turbulent transition of yield power law fluids in annuli | J. Pet. Sci. Eng. 128 (2015) 128–139 (April 2015) | 10.1016/j.petrol.2015.02.007 | paywalled (Elsevier; TDM licence only) |
| E3 | Erge, Karimi Vajargah, Ozbayoglu, van Oort | Frictional pressure loss of drilling fluids in a fully eccentric annulus | J. Nat. Gas Sci. Eng. 26 (2015) 1119–1129 | 10.1016/j.jngse.2015.07.030 | paywalled (Elsevier; TDM licence only) |
| E4 | Erge et al. | Effect of Drillstring Deflection and Rotary Speed on Annular Frictional Pressure Losses | J. Energy Resour. Technol. 136(4) (2014) | 10.1115/1.4027565 | paywalled (ASME) |
| E4c | Erge et al. | same title | OMAE2013, Nantes (paper 10448) | 10.1115/OMAE2013-10448 | paywalled; conference version of E4 |
| E5 | Erge et al. | CFD Analysis and Model Comparison of Annular Frictional Pressure Losses While Circulating Yield Power Law Fluids | SPE Bergen One Day Seminar, 2015-04-22 | 10.2118/173840-MS | paywalled |

The Krishna 2025 citation "Erge JNGSE 26:1119" (M609 register) is **E3**. The M609 record S7 can now carry its DOI.

## §2 Which paper holds the M416 coefficients?

- E1's deposited abstract, a primary publisher record, says that "correlations of critical Reynolds numbers are
  presented that predict the onset and offset of transition from laminar- to turbulent-flow regions in concentric
  and eccentric annuli". It also says that "a stability criterion is modified … and a correlation is proposed".
- That matches the form DrillMaster transcribed: an Re1 correlation with an eccentricity term, plus Re2. It also
  matches the BoreTHM secondary citation (SPE D&C 30(3), eqs. 17–18).
- E2's title is also about transition, and its abstract was not deposited.

**Conclusion:** attribution to E1 is *supported at abstract level*, but it is **not confirmed**. The equation
numbers and coefficient values have not been read in E1, E1c or E2. The coefficients stay NOT VERIFIED.

E1's abstract also reports that rotation with a free drillstring *increased* pressure losses. This is used only as
context in the M637 rotation blocker; it is not a source for any equation.

## §3 Transcription audit (`tools/quality/erge_correlation_audit_m649.py`)

Evidence file: `m601-m700-evidence/m649_erge_correlation_audit.txt`. Domain: 0.1 < n′ < 1, 0.3 ≤ κ ≤ 0.99, on a
300 × 300 grid.

| Check | Result |
|---|---|
| Retyped formulas against `hydraulics_hb_slot.transition_band` | identical (difference 0) |
| Band ordering inside the fitted Re2 range 0.15 < n′ < 0.4 | Re2/Re1 ∈ [1.839, 3.883]; never inverted |
| Band ordering outside that range | **inverted** (Re2 ≤ Re1) for n′ ≳ 0.90 (6 841 of 90 000 cells); for example n′ = 1, κ = 0.5 gives Re1 3059, Re2 2900 |
| Re1 monotone in n′; κ factor positive | yes; minimum 1.333 |

The inversion confirms that M416's existing refusal of Re_G ≥ Re1 outside 0.15 < n′ < 0.4 is **necessary**, not
just conservative. Without it, the transitional blend would run on an inverted interval.
`tests/test_m647_erge_audit.py` now guards both the low-n′ and the high-n′ (inverted) cases.

## §4 Proposals (owner decision required; nothing applied)

| ID | Proposal | Effect | Gate |
|---|---|---|---|
| EP-1 | Update `UNVERIFIED_CRITERIA["erge-2015"]` to cite E1 by its confirmed title and state "attribution supported at abstract level (Crossref); coefficients not read" | note text only; numbers and replay unchanged | owner review of the citation wording |
| EP-2 | Carry the E3 DOI in the M609 register S7 and in Krishna-related records | documentation only | none (can be done as a record correction) |
| EP-3 | Obtain lawful full text of E1 (SPE) and E2 (Elsevier), compare eqs. 17–18 line by line with M416, and record the result | this is what can change NOT VERIFIED to VERIFIED, or produce a coefficient correction proposal | licence / P-gate for paywalled sources |
| EP-4 | Implement the eccentric Re1 term (−0.019·e·N^−0.868·κ) | **not proposed**: the term is transcribed from the secondary source only, and M627 already refuses non-laminar flow | — |

No coefficient correction is proposed: no primary text has been read that would justify one.
