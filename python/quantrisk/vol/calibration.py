"""Heston calibration by Levenberg-Marquardt on implied-volatility residuals.

Why the residuals are in volatility, not price: a price residual weights a 26-day at-the-
money option and a deep-wing option by their currency gamma, so the fit spends its effort
where the vega is, not where the smile is. A volatility residual treats every quoted cell as
one observation, which is what "calibrate the surface" means.

Why Levenberg-Marquardt and not a black-box minimiser: the Jacobian is five columns and the
model is smooth, so the damped normal equations converge in tens of iterations and the
Jacobian's condition number is itself the identification diagnostic this file reports. On a
seven-to-twenty-six-day window theta is weakly identified, and the condition number says so
instead of the fit pretending otherwise.

No SciPy: the solve is five by five, and adding a dependency for it would change the
project's dependency budget for no numerical gain.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from quantrisk import fast
from quantrisk.vol.surface import Surface, information_set

# The box is a prior stated in public, not a numerical convenience. A nine-to-twenty-six-day
# window identifies the short variance and the local skew; it does not identify the mean
# reversion speed or the long-run variance, and an unconstrained fit drives both to
# absurdities (kappa to zero, theta to a hundred-vol) that still fit the quotes. The bounds
# below are the range a single-name equity index plausibly occupies, and the reported
# condition number says how weakly the data constrains the interior.
LOWER = np.array([0.005, 0.5, 0.005, 0.05, -0.95])
UPPER = np.array([0.25, 12.0, 0.25, 2.0, 0.30])
NAMES = ("v0", "kappa", "theta", "xi", "rho")


@dataclass(frozen=True)
class HestonParameters:
    v0: float
    kappa: float
    theta: float
    xi: float
    rho: float

    def as_array(self) -> np.ndarray:
        return np.array([self.v0, self.kappa, self.theta, self.xi, self.rho])

    @classmethod
    def from_array(cls, values: np.ndarray) -> HestonParameters:
        return cls(*(float(value) for value in values))

    def as_dict(self) -> dict[str, float]:
        return dict(zip(NAMES, self.as_array().tolist(), strict=True))

    @property
    def feller_satisfied(self) -> bool:
        """2 kappa theta >= xi^2: the variance never reaches zero under exact CIR."""
        return 2.0 * self.kappa * self.theta >= self.xi * self.xi

    @property
    def long_run_volatility(self) -> float:
        return float(np.sqrt(max(self.theta, 0.0)))


@dataclass(frozen=True)
class CalibrationResult:
    parameters: HestonParameters
    rmse_vol_points: float
    max_abs_error_vol_points: float
    quotes: int
    expiries: int
    iterations: int
    converged: bool
    condition_number: float
    seconds: float
    initial: HestonParameters
    history: tuple[float, ...] = field(default_factory=tuple)
    theta_anchored: bool = True
    at_bound: tuple[str, ...] = ()
    stop_reason: str = "relative-improvement"

    def as_dict(self) -> dict[str, object]:
        return {
            "parameters": self.parameters.as_dict(),
            "feller_satisfied": self.parameters.feller_satisfied,
            "long_run_volatility": self.parameters.long_run_volatility,
            "rmse_vol_points": self.rmse_vol_points,
            "max_abs_error_vol_points": self.max_abs_error_vol_points,
            "quotes": self.quotes,
            "expiries": self.expiries,
            "iterations": self.iterations,
            "converged": self.converged,
            "condition_number": self.condition_number,
            "seconds": self.seconds,
            "initial": self.initial.as_dict(),
            "theta_anchored": self.theta_anchored,
            "at_bound": list(self.at_bound),
            "stop_reason": self.stop_reason,
        }


def _model_volatility(parameters: np.ndarray, quotes: Surface) -> np.ndarray:
    """Model implied volatility at every quote, in forward space."""
    values = np.full(len(quotes), 5.0)  # a 500-vol-point penalty for an unpriceable cell
    for expiry in quotes.expiries:
        mask = quotes.expiry == np.datetime64(expiry, "D")
        if not int(mask.sum()):
            continue
        forward = float(quotes.forward[mask][0])
        years = float(quotes.years[mask][0])
        price = fast.heston_curve(
            strikes=quotes.strike[mask],
            spot=forward,
            rate=0.0,
            dividend=0.0,
            initial_variance=float(parameters[0]),
            kappa=float(parameters[1]),
            theta=float(parameters[2]),
            xi=float(parameters[3]),
            rho=float(parameters[4]),
            maturity=years,
            is_call=True,
            threads=1,
        )
        # The curve is priced as calls; a put is the same integral by parity, and the
        # quotes carry both sides. Inverting the call price of a put strike would be wrong,
        # so each side is converted back through parity before inversion.
        discounted_strike = quotes.strike[mask]
        put_price = np.maximum(price - forward + discounted_strike, 0.0)
        selected = np.where(quotes.is_call[mask], price, put_price)
        volatility = fast.implied_volatility(
            price=selected,
            spot=np.full(int(mask.sum()), forward),
            strike=quotes.strike[mask],
            rate=np.zeros(int(mask.sum())),
            dividend=np.zeros(int(mask.sum())),
            maturity=np.full(int(mask.sum()), years),
            is_call=quotes.is_call[mask],
        )
        usable = np.isfinite(volatility) & (volatility > 0.0)
        values[mask] = np.where(usable, volatility, 5.0)
    return values


def _residuals(parameters: np.ndarray, quotes: Surface) -> np.ndarray:
    return _model_volatility(parameters, quotes) - quotes.implied_volatility


def _cost(parameters: np.ndarray, quotes: Surface) -> float:
    residual = _residuals(parameters, quotes)
    return float(residual @ residual)


def _jacobian(
    parameters: np.ndarray, quotes: Surface, free: np.ndarray, step: float = 1e-5
) -> np.ndarray:
    """Central-free forward differences, only along the coordinates that may move."""
    base = _residuals(parameters, quotes)
    columns = []
    for index in np.flatnonzero(free):
        bump = step * max(1.0, abs(parameters[index]))
        shifted = parameters.copy()
        shifted[index] = min(max(shifted[index] + bump, LOWER[index]), UPPER[index])
        denominator = shifted[index] - parameters[index]
        if denominator == 0.0:
            columns.append(np.zeros_like(base))
            continue
        columns.append((_residuals(shifted, quotes) - base) / denominator)
    return np.column_stack(columns)


def _at_the_money_volatility(surface: Surface, expiry) -> float:
    mask = surface.expiry == np.datetime64(expiry, "D")
    distances = np.abs(np.log(surface.strike[mask] / surface.forward[mask]))
    nearest = int(np.argmin(distances))
    return float(surface.implied_volatility[mask][nearest])


def theta_anchor(surface: Surface) -> float:
    """Long-run variance, anchored to the longest tenor's at-the-money variance.

    A nine-to-twenty-six-day window cannot separate the mean-reversion speed from the
    long-run level: raise theta and lower kappa and the window looks the same. Left free,
    the fit walks both to a bound and reports a number the data never identified. The longest
    tenor's at-the-money variance is the closest thing to a long-run level this snapshot
    contains, so theta is set to it and the other four parameters are fitted.
    """
    longest = max(
        surface.expiries,
        key=lambda expiry: surface.years[surface.expiry == np.datetime64(expiry, "D")][0],
    )
    return max(_at_the_money_volatility(surface, longest) ** 2, LOWER[2])


def starting_point(surface: Surface) -> HestonParameters:
    """A deterministic start: short-dated ATM variance, anchored theta, no skew."""
    ordered = sorted(
        surface.expiries,
        key=lambda expiry: surface.years[surface.expiry == np.datetime64(expiry, "D")][0],
    )
    front_variance = _at_the_money_volatility(surface, ordered[0]) ** 2
    return HestonParameters(
        v0=max(front_variance, LOWER[0]),
        kappa=2.0,
        theta=theta_anchor(surface),
        xi=0.5,
        rho=-0.5,
    )


def calibrate(
    surface: Surface,
    *,
    initial: HestonParameters | None = None,
    per_expiry: int = 9,
    max_iterations: int = 60,
    tolerance: float = 1e-7,
    anchor_theta: bool = True,
) -> CalibrationResult:
    """Fit Heston to the out-of-the-money information set by damped least squares."""
    quotes = information_set(surface, per_expiry=per_expiry)
    start = initial or starting_point(surface)
    free = np.array([True, True, not anchor_theta, True, True])
    target_theta = theta_anchor(surface) if anchor_theta else float(start.theta)

    parameters = np.clip(start.as_array(), LOWER, UPPER)
    parameters[2] = target_theta
    moving = parameters[free]
    lower = LOWER[free]
    upper = UPPER[free]

    def full(values: np.ndarray) -> np.ndarray:
        assembled = parameters.copy()
        assembled[free] = values
        return assembled

    began = time.perf_counter()
    cost = _cost(parameters, quotes)
    damping = 1e-3
    iterations = 0
    converged = False
    stop_reason = "max-iterations"
    history = [float(np.sqrt(2.0 * cost / len(quotes)))]

    for iteration in range(1, max_iterations + 1):
        iterations = iteration
        jacobian = _jacobian(full(moving), quotes, free)
        normal = jacobian.T @ jacobian
        gradient = jacobian.T @ _residuals(full(moving), quotes)
        diagonal = np.maximum(np.diag(normal), 1e-12)
        accepted = False
        for _ in range(40):
            damped = normal + damping * np.diag(diagonal)
            try:
                step = np.linalg.solve(damped, -gradient)
            except np.linalg.LinAlgError:
                damping *= 10.0
                continue
            trial = np.clip(moving + step, lower, upper)
            trial_cost = _cost(full(trial), quotes)
            if trial_cost < cost:
                improvement = (cost - trial_cost) / max(cost, 1e-30)
                moving = trial
                cost = trial_cost
                damping = max(damping / 3.0, 1e-12)
                accepted = True
                history.append(float(np.sqrt(2.0 * cost / len(quotes))))
                if improvement < tolerance:
                    converged = True
                break
            damping *= 4.0
            if damping > 1e12:
                break
        if not accepted:
            stop_reason = "no-accepted-step"
            converged = True
            break
        if converged:
            stop_reason = "relative-improvement"
            break

    parameters = full(moving)
    at_bound = tuple(
        name
        for name, value, low, high in zip(NAMES, parameters, LOWER, UPPER, strict=True)
        if min(abs(value - low), abs(value - high)) <= 1e-6
    )
    seconds = time.perf_counter() - began
    residual = _residuals(parameters, quotes)
    jacobian = _jacobian(parameters, quotes, free)
    condition = float(np.linalg.cond(jacobian))
    return CalibrationResult(
        parameters=HestonParameters.from_array(parameters),
        rmse_vol_points=float(np.sqrt(residual @ residual / residual.size) * 100.0),
        max_abs_error_vol_points=float(np.max(np.abs(residual)) * 100.0),
        quotes=len(quotes),
        expiries=len(quotes.expiries),
        iterations=iterations,
        converged=converged,
        condition_number=condition,
        seconds=seconds,
        initial=start,
        history=tuple(history),
        theta_anchored=anchor_theta,
        at_bound=at_bound,
        stop_reason=stop_reason,
    )
