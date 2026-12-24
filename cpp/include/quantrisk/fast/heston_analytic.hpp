#pragma once

#include <cstddef>

#include "quantrisk/core/types.hpp"

/// Semi-analytic Heston pricing and Black-Scholes implied volatility.
///
/// The simulation in `stochastic/heston.hpp` is the right tool for path-dependent payoffs
/// and for measuring discretisation bias, but it is the wrong tool for calibration: a
/// least-squares fit needs a price whose error is quadrature error in the sixth decimal,
/// not a Monte Carlo standard error in the second. This file therefore adds the
/// characteristic-function route, which is what a calibrator has to have.
///
/// The formulation is the "little Heston trap" one (Albrecher, Mayer, Schoutens and
/// Tistaert, 2007): the branch of `d` is chosen so the complex logarithm never wraps when
/// `T` is large, which is the failure mode of the 1993 paper's original branch. The price
/// comes from Lewis's single-integral representation, evaluated with composite
/// Gauss-Legendre quadrature on a geometrically growing grid.
///
/// Both entry points take a maturity in years, a continuously compounded rate and dividend
/// yield, and a variance level `v` (not a volatility). They do not validate: the callers
/// that face a user are the Python calibrator and the service, which check once per set.
namespace quantrisk::fast {

struct HestonAnalyticMarket {
    Real spot = 0.0;
    Real rate = 0.0;
    Real dividend_yield = 0.0;
    Real initial_variance = 0.0; ///< v_0
    Real kappa = 0.0;
    Real theta = 0.0;
    Real xi = 0.0;
    Real rho = 0.0;
    Real maturity = 0.0;
};

/// Discounted European call. Requires `spot > 0`, `strike > 0`, `maturity > 0`,
/// `initial_variance >= 0`, `theta >= 0`, `kappa >= 0`, `|rho| < 1`, `xi >= 0`.
// python: internal -- no separate binding: `fast.heston_price` selects the side by flag.
[[nodiscard]] Real heston_call(const HestonAnalyticMarket &market, Real strike);

/// Put by put-call parity, which is exact for the model and not a second integral.
// python: internal -- no separate binding: `fast.heston_price` selects the side by flag.
[[nodiscard]] Real heston_put(const HestonAnalyticMarket &market, Real strike);

/// Black-Scholes implied volatility of an observed price.
///
/// Newton on vega with a bisection fallback, so a quote that sits below intrinsic value or
/// above the spot level -- stale, crossed, or not a European claim -- returns NaN instead
/// of a fabricated number. The tolerance is on the price, in the quote's own currency.
[[nodiscard]] Real implied_volatility(Real price, Real spot, Real strike, Real rate,
                                      Real dividend_yield, Real maturity, bool is_call);

/// Quadrature nodes actually evaluated per price, so a report can say what it paid.
[[nodiscard]] std::size_t heston_quadrature_nodes();

} // namespace quantrisk::fast
