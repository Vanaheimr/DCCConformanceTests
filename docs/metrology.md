# Metrology

[Documentation](README.md) · [Project overview](../README.md)

- [First-order GUM propagation for correlated inputs](#first-order-gum-propagation-for-correlated-inputs)
- [Effective degrees of freedom and uncertainty budgets](#effective-degrees-of-freedom-and-uncertainty-budgets)
- [Monte Carlo propagation under GUM Supplement 1](#monte-carlo-propagation-under-gum-supplement-1)
- [Validate GUM results with Monte Carlo](#validate-gum-results-with-monte-carlo)
- [Joint Monte Carlo propagation under GUM Supplement 2](#joint-monte-carlo-propagation-under-gum-supplement-2)
- [Conformity assessment and decision risks](#conformity-assessment-and-decision-risks)
- [Conformity statements in complete certificates](#conformity-statements-in-complete-certificates)
- [Joint conformity of several properties](#joint-conformity-of-several-properties)
- [Calibration curves and permissible errors](#calibration-curves-and-permissible-errors)

DCC.NET and DCC.TS convert scalar readings to volts, amperes and watts
and must reject incompatible dimensions. Decimal expectations cover SI
prefixes and precision boundaries.

## First-order GUM propagation for correlated inputs

The [GUM vectors](../vectors/gum.py) exercise the public `DCCGum` APIs using
D-SI covariance matrices or standard uncertainties and correlation matrices.
The original propagation set contains 34 CI cases per library, including
17 expected rejections. Nightly runs
60 cases with additional full-rank and singular Gram matrices up to 10 × 10.
The Python reference uses exact fractions to sum diagonal and pair terms
and evaluates square roots with 180 decimal digits. The suite compares
all variances and cross-covariances exactly and allows rounding of roots
at the precision of the common decimal range.

The signed sensitivities are supplied at the operating point. Cases cover
power and resistance derived from a shared voltage and current, SI prefix
changes, perfect and near-perfect correlations, cancellation down to
10⁻²⁸, zero uncertainties, incompatible units and invalid matrices.
The model is linearized. It does not infer a distribution or confidence
level from a coverage factor.

For 7 CI and 33 Nightly propagation matrices the suite exchanges structured D-SI XML
and compact XML lists in all six native directions. Each receiver gets the matrix
only through XML, together with the Jacobian and coverage factor. The XSD
check embeds the local compact type in a multivariate uncertainty region.
The suite checks the order, units and values of every column even when a
sensitivity is zero. Chromium, Firefox and WebKit exchange matrices between
browser TypeScript and native .NET and Rust. Rust/Wasm exchanges matrices
with native .NET and live TypeScript in the same browser.

## Effective degrees of freedom and uncertainty budgets

[Phases 13 and 14](../vectors/gum_budget.py) add 39 CI and 53 Nightly cases
to the first-order suite (73 and 113 GUM cases in total). DCC.NET, DCC.TS and
DCC.RS evaluate the same signed sensitivity rows, including TypeScript
and WebAssembly in all three browsers. Eleven additional matrices cross
each implementation boundary in structured and compact D-SI XML. The row, degrees and probability are
separate model parameters. No private budget vocabulary is added to DCC.

- For each input, the budget gives the signed standard contribution and
  diagonal variance. Each nonzero pair reports covariance, correlation
  and the full signed cross term. The allocation assigns half the cross
  term to each input. A negative share or a share above one is possible.
  Fractions are undefined at exact cancellation.
- The [JCGM 100 G.6.4](https://www.bipm.org/documents/20126/2071204/JCGM_100_2008_E.pdf)
  calculation uses the exact rational Welch–Satterthwaite estimate
  `νeff = uc⁴ / Σ((ci ui)⁴ / νi)`. The Student-t factor uses the lower
  integer degree even when the displayed estimate rounds up. All-known
  contributions use the normal limit. The automatic calculation rejects
  zero variance and active correlations with estimated variances. Fixed
  factors remain available for those budgets.
- The Python oracle computes allocations as `ci (U c)i` with rational
  arithmetic. The 26 reference quantiles come from high-precision
  incomplete beta inversion and the inverse error function, independently
  of the libraries. The test compares the 16-place factor exactly and
  checks both standard and expanded uncertainty. [Regression tests](../tests/test_gum_budget.py)
  cover cancellation, near-integer truncation and signed allocations.

## Monte Carlo propagation under GUM Supplement 1

The [Monte Carlo vectors](../vectors/monte_carlo.py) check the scalar method
in [JCGM 101:2008, sections 7.6–7.9](https://www.bipm.org/documents/20126/2071204/JCGM_101_2008_E.pdf#page=38).
CI runs 33 cases per library. Nightly runs 40, including 32,768-trial
simulations and an adaptive 99.5 % interval. Thirteen invalid requests
exercise input and budget validation. Fixed trial counts are test fixtures
and make no general claim about the precision of a measurement.

The Python reference uses a shared deterministic seed, independent decimal
logarithms and square roots, centered residuals and explicit order statistics.
It checks both symmetric and shortest coverage intervals, ties, singular
covariances and the four adaptive stopping statistics. Tests also compare
sample moments with analytical results for a squared rectangular input and
the power of correlated voltage and current inputs.

All six ordered pairs of DCC.NET, DCC.TS and DCC.RS exchange all 128 output values of each of three
seeded simulations as `si:realListXMLList` and the corresponding scalar
results as `si:real` with `si:coverageIntervalMU`. The suite checks the XML
against the D-SI schema and verifies the sample order. The receiver
recomputes the statistics from the sample list without access to the model
or seed and separately reads the interval. Browser TypeScript exchanges
these documents with both .NET and native Rust. Including those exchanges,
there are 57 TypeScript checks per engine in CI and 64 in Nightly.
The [WebAssembly run](browsers.md#rust-webassembly) checks the same
simulation inputs independently and adds 24 exchanges per engine.

## Validate GUM results with Monte Carlo

The [validation vectors](../vectors/validation.py) exercise
[JCGM 101:2008, section 8](https://www.bipm.org/documents/20126/2071204/JCGM_101_2008_E.pdf#page=41)
in DCC.NET, DCC.TS and DCC.RS, including TypeScript and Rust in browsers.
CI runs 29 cases per library and Nightly
runs 34. Ten requests check rejection of incompatible units and probabilities,
invalid intervals, precision, factors and batch budgets.

The Python reference uses pooled sample statistics to derive the comparison
tolerance δ. It tests the four batch statistics against δ/5 and compares
both endpoint differences with δ, including ties. Cases cover the first
adaptive rows in JCGM 101 tables 2 and 3, a Gaussian input, a squared
uniform input with zero sensitivity at the origin and a controlled shift
between batches. The shift produces endpoint agreement before the simulation
stabilizes. The outcome remains inconclusive until the stricter test passes.

Ten cases transfer pairs of D-SI quantities in all six native directions. The suite
validates each `si:expandedMU` and `si:coverageIntervalMU` document against
the D-SI schema. The receiving library recomputes the endpoint comparison
using only those two readings and the requested precision. The data do
not establish convergence. Each browser runs 69 TypeScript checks in CI
and 74 in Nightly. WebAssembly runs the same 29 or 34 direct cases plus
40 exchanges with live TypeScript and native .NET.

## Joint Monte Carlo propagation under GUM Supplement 2

The [joint vectors](../vectors/joint.py) exercise
[JCGM 102:2011, sections 7.6–7.8](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=36).
CI runs 37 cases per library, including ten invalid requests. Nightly runs
44 with larger simulations and models of up to eight outputs. Each trial
keeps its outputs together. The example in equation (22) uses one common
rectangular input and two independent normal inputs. Its two output
variances are both 2 and the covariance is 1.9.

The independent Python reference orthogonalizes centered columns in
observation space to check the Mahalanobis distances. It also checks
rectangular regions, rank-deficient samples, boundary ties, small
covariances and grid approximations to the smallest coverage region.
Closed regions include the point at rank ceil(pM) and all ties. Three
controlled adaptive runs test stabilization, changing correlation and
changing tail weight with fixed marginal means and variances.

Ten cases exchange both structured `si:realList` and compact
`si:realListXMLList` across all six ordered pairs. The receiving library reads
the estimates, units, covariance entries with their product units,
region type, probability and common factor from schema-validated XML.
Browser TypeScript imports .NET and Rust documents and generates its own for
both native readers. This gives 117 TypeScript checks per browser in CI and
124 in Nightly. The WebAssembly run adds 80 exchanges to the direct cases.

## Conformity assessment and decision risks

The [conformity vectors](../vectors/conformity.py) exercise binary decision rules
from [JCGM 106:2012, sections 7–9 and Annex A.5](https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf).
CI runs 63 cases per library and Nightly runs 96, including 16 invalid requests.
Tests cover inclusive one- and two-sided limits, asymmetric acceptance,
guarded acceptance and rejection, existing MPE decisions, measurement
capability, bounds from coverage intervals and empirical distributions.
The diode, pressure vessel, motor oil and resistor examples use the original
inputs with unrounded intermediate values.

The independent Python reference evaluates normal probabilities with a
positive-term series. For process risks it conditions on the measurement and
integrates with Simpson's rule. The libraries condition on the true property
and use Gauss-Legendre quadrature. Comparisons with the numerical process
reference allow an absolute difference of 10⁻¹⁵. All three libraries must agree
at every reported digit. Tests count false acceptances and false rejections
over the entire population and check conservation of probability.

Fourteen cases exchange XSD-validated D-SI quantities and sample lists
in all six directions between DCC.NET, DCC.TS and DCC.RS. Each reader receives the specification separately and recomputes
the decision from `si:standardMU`, `si:expandedMU`, `si:coverageIntervalMU`
or the output samples in `si:realListXMLList`. For sample lists the measured
value also travels separately. Each browser runs 119 TypeScript checks in CI
and 152 in Nightly, including bidirectional transfers with .NET and Rust.
WebAssembly runs the same 63 or 96 direct cases plus 56 exchanges with
live TypeScript and native .NET.

## Conformity statements in complete certificates

The [decision vectors](../vectors/decisions.py) exercise
[ILAC-G8:09/2019 §4.2](https://sys.global-aci.org/uploads/documents/ILAC_G8_09_2019.pdf#page=9)
and [JCGM 106 §8](https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf).
CI runs 35 cases per library and Nightly runs 53. Both exchange complete
certificates between .NET, Rust, Node and Chromium, Firefox and WebKit. Each
direction covers 17 certificates in CI and 34 in Nightly, each as canonical
XML and mCBOR-DCC. Writers must agree byte for byte. Each browser runs 171
decision checks in CI and 325 in Nightly.

The Python reference uses signed distances to each tolerance limit. The
binary rule accepts the endpoints. With a positive non-binary guard the
inner edge and tolerance limit are conditional passes and the outer edge
is a conditional failure. A zero guard includes the tolerance endpoint.
Separate DCC policies allow pass/noPass and noFail/fail. The
`DCC-Decision/1` convention and tie choices are local to this profile.

The receiver gets the agreed limits and rule separately. It reads the
measurements and expanded uncertainties from the certificate, recomputes
the decisions and checks `dcc:convention`, the ordered `refId` tokens and
`dcc:conformity` or `dcc:conformityXMLList`. Mutations include swapped
references, changed readings, uncertainties, rule text, list lengths,
status order and incorrect scalar/list selection. Native Schematron
checks also exercise `REF-UNKNOWN` and `SPACE-STATUS` on the original XML.
A schema-valid certificate can contain inconsistent decisions.

The [WebAssembly checks](browsers.md#rust-webassembly) exercise the
standalone decisions and compare the complete XML and mCBOR-DCC outputs
with browser TypeScript and native .NET. Removing only the issued
statements must recover the original draft, including identifiers,
metadata, unit spellings and decimal scale. The statement result does
not attest the signature or signer.

## Joint conformity of several properties

The [joint vectors](../vectors/joint_conformity.py) extend the specific and
global risk concepts of [JCGM 106](https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf)
to a complete vector of properties. See also the
[IUPAC/CITAC guide on multicomponent risks](https://doi.org/10.1515/pac-2019-0906).
The geometry follows the boxes and ellipsoids used for coverage in
[JCGM 102 §7.7](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=36).
Here the parties supply the tolerance and acceptance regions separately.
The profile does not infer a specification from a coverage region.

- Acceptance depends on the measured vector. Conformance probability
  counts complete posterior vectors inside tolerance. Two fixtures have
  identical marginal pass rates of 50% but joint rates of 50% and 0%.
  Probability thresholds use the exact sample counts before rounding.
- Global risks count false acceptance and false rejection over the full
  set of property and measurement pairs. The Gaussian models exercise
  process variation, measurement error, bias and singular covariances.
- The [Python reference tests](../tests/test_joint_conformity.py) check
  analytic probability limits and risk accounting. The reference solves
  the ellipsoid equations with rational elimination, including the
  support constraint for singular shapes.

CI checks 55 cases in .NET, TypeScript, Rust and WebAssembly. Nightly
checks 66, including 16 invalid inputs and seven schema-valid mutations.
The latter include changes to an individual axis rule or reference that
leave both the aggregate verdict and individual status values intact. Six certificates in CI and nine in Nightly travel each way
as XML and mCBOR-DCC. Each carries individual decisions plus one aggregate
`dcc:conformity` with ordered references. Each reader recomputes the
decisions using the separately agreed rule. The local `DCC-Joint/1`
description records both regions and coordinate units. It is specific to
this profile. Rust checks ellipsoid membership through the positive
semidefiniteness of the augmented shape matrix. It preserves singular
support and scales high-precision samples without rounding at the boundary.
All four targets also compare empirical and simulated probabilities,
including zero standard uncertainties and correlated, non-centred inputs.
Chromium, Firefox and WebKit each run 99 joint checks in CI and 134 in
Nightly, including exchanges with .NET and Rust in both directions.

## Calibration curves and permissible errors

The [calibration vectors](../vectors/calibration.py) run against the public
`DCCCalibrationCurve` APIs in DCC.NET and DCC.TS and `CalibrationCurve`
in Rust, including the `calibrate` WebAssembly binding. CI runs 60 cases per
library and Nightly runs 144, including a sweep through six segments of a
shuffled table. The reference values come from explicit examples and a
closed-form expression for the chords of a parabola. The suite compares
decimal strings numerically, including 10⁻²⁸ A and integers above 2⁵³.
Only the repeating third and irrational square root cases allow an absolute
difference of 10⁻²⁶ in the reported unit.

Tests cover correction and error signs, prefixes, independent uncertainties
at both calibration inputs and the live reading, mixed coverage factors,
extrapolation with explicit permission, invalid tables and unit mismatches.
All three libraries compare errors with a relative limit, an optional absolute
floor and an optional guard band. These tests check the selected mathematical
model and decision rule. Six additional curve cases explicitly correlate the
sorted point corrections and live reading. They check the reference slope,
exact cancellation at one third, signed extrapolation weights, the right-hand
derivative at an interior knot and conversion between amperes and milliamperes.

For 32 cases each writer exports two D-SI tables in both `si:realList` and
`si:realListXMLList` form, plus the live and corrected mCBOR Tag 44252 readings.
The suite validates each table against the imported D-SI schema and checks
the order, values, prefixes and uncertainty fields of all knots against the
source. Each reader reconstructs the curve from XML, evaluates the binary
input and checks the separately decoded corrected reading. This gives 384
transfers across six native directions. In each browser, TypeScript exchanges
both formats with native .NET and Rust. WebAssembly exchanges them with
native .NET and browser TypeScript, for 256 transfers per browser API.

```sh
python conformance.py --suite metrology --strict
python conformance.py --suite metrology --extended --strict --export
node runners/browser.mjs --metrology
node runners/wasm.mjs --metrology
```
