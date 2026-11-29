"""Area-adjusted accuracy and area estimates (Olofsson et al., 2014).

Stratified random sampling with the map classes as strata: Olofsson, P.,
Foody, G. M., Herold, M., Stehman, S. V., Woodcock, C. E., Wulder, M. A.
(2014). Good practices for estimating area and assessing accuracy of land
change. Remote Sensing of Environment 148, 42-57. Equations 4-10 of the paper.

``area_accuracy`` takes the sample counts (rows = map class, columns =
reference class) and the mapped area of each map class, and returns the
estimated error matrix in proportions of area, overall, user's and producer's
accuracy, and the class areas, each with a standard error.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

Z_95 = 1.96
"""Normal quantile for a 95 % confidence interval."""


@dataclass
class AreaAccuracy:
    """Estimates of :func:`area_accuracy`; arrays are per class, in input order.

    A confidence interval is ``estimate ± Z_95 * se``. A standard error is NaN
    where a stratum has fewer than two sample units.
    """

    proportions: Any
    """Estimated error matrix ``p_ij`` in proportions of area (Table 9)."""
    weights: Any
    """Mapped area proportion ``W_i`` of each map class."""
    overall: float
    overall_se: float
    users: Any
    users_se: Any
    producers: Any
    producers_se: Any
    area_proportions: Any
    """Estimated proportion of area of each reference class, ``p_.k``."""
    area_proportions_se: Any
    areas: Any
    """Estimated area of each class, in the unit of ``mapped_areas``."""
    areas_se: Any


def area_accuracy(counts: Any, mapped_areas: Any) -> AreaAccuracy:
    """Stratified estimators of Olofsson et al. (2014).

    ``counts[i][j]`` is the number of sample units mapped as class ``i`` and
    labelled ``j`` in the reference; ``mapped_areas[i]`` is the mapped area of
    class ``i`` (pixels, hectares, any unit: areas come back in it).
    """
    import numpy as np

    n = np.asarray(counts, dtype="float64")
    a_map = np.asarray(mapped_areas, dtype="float64")
    if n.ndim != 2 or n.shape[0] != n.shape[1]:
        raise ValueError(f"the sample counts must be a square matrix, got shape {n.shape}")
    if a_map.shape != (n.shape[0],):
        raise ValueError(f"{n.shape[0]} classes but {a_map.size} mapped areas")
    if (n < 0).any() or (a_map < 0).any():
        raise ValueError("sample counts and mapped areas cannot be negative")
    a_tot = float(a_map.sum())
    if a_tot <= 0:
        raise ValueError("the mapped areas add up to 0")

    w = a_map / a_tot
    n_i = n.sum(axis=1)  # sample units per map class (stratum)
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(n_i[:, None] > 0, n / n_i[:, None], 0.0)  # n_ij / n_i.
        dof = np.where(n_i > 1, n_i - 1, np.nan)  # n_i. - 1
        p = w[:, None] * share  # eq. 4
        p_col = p.sum(axis=0)  # p_.k
        diag = np.diag(p)

        users = np.where(n_i > 0, np.diag(share), np.nan)
        producers = np.where(p_col > 0, diag / p_col, np.nan)
        overall = float(diag.sum())

        # Eq. 5 (overall), eq. 6 (user's), eq. 7 (producer's).
        # A map class without sample units adds nothing (its accuracy is unknown).
        sampled = n_i > 0
        overall_var = float(np.sum(np.where(sampled, w**2 * users * (1 - users) / dof, 0.0)))
        users_var = users * (1 - users) / dof
        n_hat_col = (a_map[:, None] * share).sum(axis=0)  # N̂_.j
        producers_var = np.full(len(w), np.nan)
        for j in range(len(w)):
            others = [i for i in range(len(w)) if i != j]
            first = a_map[j] ** 2 * (1 - producers[j]) ** 2 * users_var[j]
            second = producers[j] ** 2 * np.sum(
                np.where(
                    sampled[others],
                    a_map[others] ** 2 * share[others, j] * (1 - share[others, j]) / dof[others],
                    0.0,
                )
            )
            producers_var[j] = (first + second) / n_hat_col[j] ** 2

        # Eq. 10: standard error of the estimated area proportion.
        terms = (w[:, None] * p - p**2) / dof[:, None]
        area_var = np.sum(np.where(sampled[:, None], terms, 0.0), axis=0)

    area_se = np.sqrt(area_var)
    return AreaAccuracy(
        proportions=p,
        weights=w,
        overall=overall,
        overall_se=float(np.sqrt(overall_var)),
        users=users,
        users_se=np.sqrt(users_var),
        producers=producers,
        producers_se=np.sqrt(producers_var),
        area_proportions=p_col,
        area_proportions_se=area_se,
        areas=p_col * a_tot,  # eq. 9
        areas_se=area_se * a_tot,
    )
