## 9.1 Inverse problem and objective

Implemented objective: rᵢ = (simᵢ−obsᵢ)/σᵢ, σᵢ = max(rel_q × \|obsᵢ\|, abs_q); Φ = Σ(w_q rᵢ²)/N, where N counts included aligned well/quantity/month observations, not the sum of weights. Inner join observed and simulated months, drop nulls, optionally restrict period/exclude wells, omit all-zero series and by default omit quantities honoured by the history control in force on the 15th of each month. Default weights = 1; relative error 10% for rates, absolute floors 1 for oil/water and water injection, 100 for gas and gas injection; BHP uses absolute floor 5 (deck units: METRIC sm³/day and bar). These are configurable error scales, not measured uncertainty. Source: [<u>arsnt/hm/misfit.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/hm/misfit.py#L1-L155).

**Worked example:** two observations 100 and 50 with simulated values 110 and 45 and σ=5 for both give squared standardized residuals 4 and 1; mean misfit=2.5. If the first observation is an imposed rate, excluding it leaves only the independently predicted second residual, with mean misfit=1.

## 9.2 Sensitivity and parameter search

![Engineering Methods and References illustration 4](images/engineering-methods-and-references-004-f716be4075ec.png)

*Figure E-4. History-matching objective, sensitivity, optimization and review.*

**UPSTREAM REFERENCE. ARSNT uses scipy.optimize.least_squares with trust-region reflective (trf), bounded parameters (log10 search space for log parameters), a custom one-sided finite-difference Jacobian with parallel cases, default step 1% of parameter search range, xtol 10⁻⁴, ftol 10⁻⁶, gtol 10⁻⁸ and run budget 200 (configurable). It reuses completed cases and defaults to starting from the best prior case if available. Important distinction: the optimizer uses a fixed vector of eligible observed keys, with residuals √(w/N) × (sim−obs)/σ; missing simulated months or failed cases receive a 10-sigma penalty. Unlike the reported score, the fixed keys do not explicitly discard all-zero series and do not shrink to intersected months. Therefore optimizer objective and reported misfit need not be identical. No regularization term is established by this path. Source: [<u>arsnt/hm/jobs.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/hm/jobs.py#L550-L586). Source: [<u>arsnt/hm/jobs.py</u>](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/hm/jobs.py#L440-L550).**

**DOCUMENTED IMPLEMENTATION.** ARSNT selects observation vectors and parameters, excludes imposed control rates from independent matching targets, evaluates variants and searches bounded parameters. Proposed updates are rerun, reviewed, rebuilt through their owning modelers and confirmed. The guides describe deterministic search and sensitivity; ensemble assimilation and uncertainty quantification are not claimed.

**REVIEW.** Use consistent temporal sampling and error scales, inspect well-level and field residuals, check parameter bounds and geological plausibility, and retain alternative proposals. The SPE1 history-matching fixture uses layer 1 PERMX ×0.5 and krg_max 0.5; Norne demonstrates a real-field sensitivity/history-matching workflow. Their success does not establish forecast uniqueness.
