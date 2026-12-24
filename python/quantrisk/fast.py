# free signals: https://194-242-56-10.sslip.io/m/gh
"""Batch pricing and risk analytics over the C++20 hot path.

The functions here are thin: they hand NumPy arrays to :mod:`quantrisk._quantrisk.fast`,
which reads them in place and fills freshly allocated arrays in place. Nothing is
recomputed in Python, and no loop over records exists on this side of the boundary.

**The copy rule.** An array that is already ``float64`` and C-contiguous reaches the kernel
without being copied -- ``numpy.ascontiguousarray`` returns the same object. Anything else
(``float32``, a transposed view, a list) is converted once, here, at the caller's edge, and
the conversion is visible in the profile instead of hiding inside the binding. The binding
itself refuses a non-conforming array rather than converting it silently, so a measurement
of "zero copy" cannot be an artefact of a hidden cast.

**Threads.** ``threads=0`` means every core the machine reports; ``threads=1`` is the
single-threaded reference. Results are bitwise identical either way: the work is cut into
fixed blocks by index and reduced in block order, so the thread count changes who computes
a block, never what is computed.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ._quantrisk import fast as __core__

__all__ = [
    "aggregate_greeks",
    "greeks",
    "heston_curve",
    "heston_price",
    "implied_volatility",
    "price_european_mc",
    "price_options",
    "simulate_terminal",
    "threads",
]


def _column(name: str, values: Any) -> np.ndarray:
    """A float64 C-contiguous view of `values`, converted only when it has to be."""
    array = np.ascontiguousarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional, got shape {array.shape}")
    return array


def _flags(values: Any) -> np.ndarray:
    """A uint8 C-contiguous view of a boolean/0-1 column."""
    array = np.ascontiguousarray(values, dtype=np.uint8)
    if array.ndim != 1:
        raise ValueError(f"is_call must be one-dimensional, got shape {array.shape}")
    return array


def threads() -> int:
    """Cores the kernels use when a call passes ``threads=0``."""
    return int(__core__.default_threads())


def price_options(
    *,
    spot: Any,
    strike: Any,
    rate: Any,
    dividend: Any,
    volatility: Any,
    maturity: Any,
    is_call: Any,
    threads: int = 0,
) -> np.ndarray:
    """Black-Scholes prices for a batch of European options, one array per column."""
    return __core__.price_batch(
        _column("spot", spot),
        _column("strike", strike),
        _column("rate", rate),
        _column("dividend", dividend),
        _column("volatility", volatility),
        _column("maturity", maturity),
        _flags(is_call),
        threads,
    )


def greeks(
    *,
    spot: Any,
    strike: Any,
    rate: Any,
    dividend: Any,
    volatility: Any,
    maturity: Any,
    is_call: Any,
    threads: int = 0,
) -> dict[str, np.ndarray]:
    """Price and the five analytic Greeks, each as its own array."""
    return __core__.greeks_batch(
        _column("spot", spot),
        _column("strike", strike),
        _column("rate", rate),
        _column("dividend", dividend),
        _column("volatility", volatility),
        _column("maturity", maturity),
        _flags(is_call),
        threads,
    )


def simulate_terminal(
    *,
    spot: float,
    rate: float,
    dividend: float,
    volatility: float,
    maturity: float,
    paths: int,
    seed: int,
    threads: int = 0,
) -> np.ndarray:
    """Terminal levels of a geometric Brownian motion, in index order."""
    return __core__.simulate_terminal(
        float(spot),
        float(rate),
        float(dividend),
        float(volatility),
        float(maturity),
        int(paths),
        int(seed),
        threads,
    )


def price_european_mc(
    *,
    spot: float,
    strike: float,
    rate: float,
    dividend: float,
    volatility: float,
    maturity: float,
    is_call: bool,
    paths: int,
    seed: int,
    threads: int = 0,
) -> dict[str, float]:
    """Monte Carlo price with its own standard error, from exact terminal draws."""
    return __core__.price_european_parallel(
        float(spot),
        float(strike),
        float(rate),
        float(dividend),
        float(volatility),
        float(maturity),
        bool(is_call),
        int(paths),
        int(seed),
        threads,
    )


def heston_price(
    *,
    spot: float,
    strike: float,
    rate: float,
    dividend: float,
    initial_variance: float,
    kappa: float,
    theta: float,
    xi: float,
    rho: float,
    maturity: float,
    is_call: bool = True,
) -> float:
    """Semi-analytic Heston price for one strike."""
    return __core__.heston_price(
        float(spot),
        float(strike),
        float(rate),
        float(dividend),
        float(initial_variance),
        float(kappa),
        float(theta),
        float(xi),
        float(rho),
        float(maturity),
        bool(is_call),
    )


def heston_curve(
    *,
    strikes: Any,
    spot: float,
    rate: float,
    dividend: float,
    initial_variance: float,
    kappa: float,
    theta: float,
    xi: float,
    rho: float,
    maturity: float,
    is_call: bool = True,
    threads: int = 1,
) -> np.ndarray:
    """Heston prices across strikes for one parameter set, as a calibration needs."""
    return __core__.heston_price_batch(
        _column("strikes", strikes),
        float(spot),
        float(rate),
        float(dividend),
        float(initial_variance),
        float(kappa),
        float(theta),
        float(xi),
        float(rho),
        float(maturity),
        bool(is_call),
        threads,
    )


def implied_volatility(
    *,
    price: Any,
    spot: Any,
    strike: Any,
    rate: Any,
    dividend: Any,
    maturity: Any,
    is_call: Any,
) -> np.ndarray:
    """Black-Scholes implied volatilities; NaN where a quote is outside its no-arb band."""
    return __core__.implied_volatility_batch(
        _column("price", price),
        _column("spot", spot),
        _column("strike", strike),
        _column("rate", rate),
        _column("dividend", dividend),
        _column("maturity", maturity),
        _flags(is_call),
    )


def aggregate_greeks(
    *,
    book: dict[str, np.ndarray],
    quantity: Any,
    spot: Any,
) -> dict[str, float]:
    """Quantity-weighted Greeks across a book, as :func:`greeks` returns it."""
    return __core__.aggregate_greeks(
        book["price"],
        book["delta"],
        book["gamma"],
        book["vega"],
        book["theta"],
        book["rho"],
        _column("quantity", quantity),
        _column("spot", spot),
    )
