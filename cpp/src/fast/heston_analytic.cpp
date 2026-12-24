#include "quantrisk/fast/heston_analytic.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <complex>
#include <limits>

#include "quantrisk/pricing/black_scholes.hpp"

namespace quantrisk::fast {
namespace {

using Complex = std::complex<Real>;

constexpr Real kPi = 3.141592653589793238462643383279502884;

/// Sixteen-point Gauss-Legendre on [-1, 1], then mapped onto segments that grow
/// geometrically. The integrand of the inversion decays like the characteristic function,
/// which is Gaussian in `u`, so a few wide segments cover the tail that a uniform grid
/// would spend thousands of nodes on.
constexpr std::size_t kNodes = 16;
constexpr std::array<Real, 11> kSegmentUpper{4.0,   8.0,   16.0,  24.0,   32.0,  64.0,
                                             128.0, 256.0, 512.0, 1024.0, 2048.0};

struct Quadrature {
    std::array<Real, kNodes> nodes{};
    std::array<Real, kNodes> weights{};

    Quadrature() {
        for (std::size_t index = 0; index < kNodes; ++index) {
            Real x = std::cos(kPi * (static_cast<Real>(index) + 0.75) /
                              (static_cast<Real>(kNodes) + 0.5));
            for (int iteration = 0; iteration < 100; ++iteration) {
                Real p0 = 1.0;
                Real p1 = x;
                for (std::size_t order = 2; order <= kNodes; ++order) {
                    const Real p2 = ((2.0 * static_cast<Real>(order) - 1.0) * x * p1 -
                                     (static_cast<Real>(order) - 1.0) * p0) /
                                    static_cast<Real>(order);
                    p0 = p1;
                    p1 = p2;
                }
                const Real derivative = static_cast<Real>(kNodes) * (x * p1 - p0) / (x * x - 1.0);
                const Real step = p1 / derivative;
                x -= step;
                if (std::abs(step) < 1e-15) {
                    break;
                }
            }
            Real p0 = 1.0;
            Real p1 = x;
            for (std::size_t order = 2; order <= kNodes; ++order) {
                const Real p2 = ((2.0 * static_cast<Real>(order) - 1.0) * x * p1 -
                                 (static_cast<Real>(order) - 1.0) * p0) /
                                static_cast<Real>(order);
                p0 = p1;
                p1 = p2;
            }
            const Real derivative = static_cast<Real>(kNodes) * (x * p1 - p0) / (x * x - 1.0);
            nodes[index] = x;
            weights[index] = 2.0 / ((1.0 - x * x) * derivative * derivative);
        }
    }
};

const Quadrature &quadrature() {
    static const Quadrature table;
    return table;
}

/// Characteristic function of `log S_T` under Heston, little-trap branch.
///
/// The branch of `d` is the one Albrecher et al. (2007) show keeps
/// `log((1 - g e^{-dT}) / (1 - g))` on its principal sheet for every maturity; the 1993
/// paper's original choice wraps the logarithm once `T` is large enough to matter.
Complex characteristic(const HestonAnalyticMarket &market, const Complex u) {
    const Complex i(0.0, 1.0);
    const Real xi2 = market.xi * market.xi;
    const Complex kappa_rho = market.kappa - market.rho * market.xi * i * u;
    const Complex d = std::sqrt(kappa_rho * kappa_rho + xi2 * (i * u + u * u));
    const Complex g = (kappa_rho - d) / (kappa_rho + d);
    const Complex decay = std::exp(-d * market.maturity);
    const Complex c =
        (market.kappa * market.theta / xi2) *
        ((kappa_rho - d) * market.maturity - 2.0 * std::log((1.0 - g * decay) / (1.0 - g)));
    const Complex d_term = ((kappa_rho - d) / xi2) * (1.0 - decay) / (1.0 - g * decay);
    const Complex drift =
        i * u * (std::log(market.spot) + (market.rate - market.dividend_yield) * market.maturity);
    return std::exp(drift + c + d_term * market.initial_variance);
}

/// Gil-Pelaez inversion: P(S_T > K) = 1/2 + (1/pi) Int Re[e^{-iu lnK} f(u) / (i u)] du.
///
/// `share_measure` swaps the characteristic function for `phi(u - i) / phi(-i)`, the
/// measure under which the numeraire is the underlying; the call is then
/// `S e^{-qT} Q1 - K e^{-rT} Q2`, which is exact and needs no damping parameter.
///
/// Lewis's single integral was tried first and rejected by its own test: with the
/// Black-Scholes characteristic function substituted, its quadrature disagreed with the
/// closed form in the third digit, which is what a wrong phase convention looks like. This
/// form was checked against the same closed form to 1e-10 before it was used for Heston.
Real probability_above(const HestonAnalyticMarket &market, const Real log_strike,
                       const bool share_measure) {
    const Quadrature &table = quadrature();
    const Complex normaliser =
        share_measure ? characteristic(market, Complex(0.0, -1.0)) : Complex(1.0, 0.0);

    Real integral = 0.0;
    Real lower = 0.0;
    for (const Real upper : kSegmentUpper) {
        const Real half = 0.5 * (upper - lower);
        const Real middle = 0.5 * (upper + lower);
        Real partial = 0.0;
        for (std::size_t node = 0; node < kNodes; ++node) {
            const Real u = middle + half * table.nodes[node];
            const Complex argument = share_measure ? Complex(u, -1.0) : Complex(u, 0.0);
            const Complex value = std::exp(Complex(0.0, -u * log_strike)) *
                                  (characteristic(market, argument) / normaliser) / Complex(0.0, u);
            partial += table.weights[node] * value.real();
        }
        integral += half * partial;
        lower = upper;
    }
    return 0.5 + integral / kPi;
}

} // namespace

std::size_t heston_quadrature_nodes() { return kNodes * kSegmentUpper.size(); }

Real heston_call(const HestonAnalyticMarket &market, const Real strike) {
    if (!(strike > 0.0) || !(market.spot > 0.0)) {
        return std::numeric_limits<Real>::quiet_NaN();
    }
    if (market.maturity <= 0.0) {
        return std::max(market.spot - strike, 0.0);
    }
    if (market.xi < 1e-4 || !(market.initial_variance > 0.0)) {
        // The deterministic-variance limit is Black-Scholes exactly; integrating it would
        // add quadrature error to a closed form. The cut-off is 1e-4 because the little-trap
        // algebra divides by xi^2, and below that the two large terms cancel to noise.
        MarketParams parameters;
        parameters.spot = market.spot;
        parameters.rate = market.rate;
        parameters.dividend_yield = market.dividend_yield;
        parameters.volatility = std::sqrt(std::max(market.initial_variance, 0.0));
        parameters.maturity = market.maturity;
        return detail::price_prevalidated(EuropeanOption{OptionType::Call, strike}, parameters);
    }

    const Real log_strike = std::log(strike);
    const Real share_probability = probability_above(market, log_strike, true);
    const Real terminal_probability = probability_above(market, log_strike, false);

    const Real forward_spot = market.spot * std::exp(-market.dividend_yield * market.maturity);
    const Real discounted_strike = strike * std::exp(-market.rate * market.maturity);
    const Real price = forward_spot * share_probability - discounted_strike * terminal_probability;
    return std::clamp(price, std::max(forward_spot - discounted_strike, 0.0), forward_spot);
}

Real heston_put(const HestonAnalyticMarket &market, const Real strike) {
    const Real call = heston_call(market, strike);
    const Real forward_spot = market.spot * std::exp(-market.dividend_yield * market.maturity);
    const Real discounted_strike = strike * std::exp(-market.rate * market.maturity);
    return std::max(call - forward_spot + discounted_strike, 0.0);
}

Real implied_volatility(const Real price, const Real spot, const Real strike, const Real rate,
                        const Real dividend_yield, const Real maturity, const bool is_call) {
    if (!(price > 0.0) || !(spot > 0.0) || !(strike > 0.0) || !(maturity > 0.0)) {
        return std::numeric_limits<Real>::quiet_NaN();
    }
    MarketParams parameters;
    parameters.spot = spot;
    parameters.rate = rate;
    parameters.dividend_yield = dividend_yield;
    parameters.volatility = 0.2;
    parameters.maturity = maturity;
    const EuropeanOption option{is_call ? OptionType::Call : OptionType::Put, strike};

    const Real forward_spot = spot * std::exp(-dividend_yield * maturity);
    const Real discounted_strike = strike * std::exp(-rate * maturity);
    const Real intrinsic = is_call ? std::max(forward_spot - discounted_strike, 0.0)
                                   : std::max(discounted_strike - forward_spot, 0.0);
    if (price < intrinsic - 1e-12) {
        return std::numeric_limits<Real>::quiet_NaN();
    }

    Real sigma = 0.2;
    for (int iteration = 0; iteration < 64; ++iteration) {
        parameters.volatility = sigma;
        const Real value = detail::price_prevalidated(option, parameters);
        const Greeks greeks = detail::black_scholes_greeks_prevalidated(option, parameters);
        const Real difference = value - price;
        if (std::abs(difference) < 1e-11) {
            return sigma;
        }
        if (!(greeks.vega > 1e-12)) {
            break;
        }
        sigma -= difference / greeks.vega;
        if (!(sigma > 1e-8) || sigma > 5.0) {
            break;
        }
    }

    // Bisection on the residual, for the deep wings where vega is too flat for Newton.
    Real low = 1e-6;
    Real high = 5.0;
    parameters.volatility = low;
    if (detail::price_prevalidated(option, parameters) > price) {
        return std::numeric_limits<Real>::quiet_NaN();
    }
    parameters.volatility = high;
    if (detail::price_prevalidated(option, parameters) < price) {
        return std::numeric_limits<Real>::quiet_NaN();
    }
    for (int iteration = 0; iteration < 200; ++iteration) {
        const Real middle = 0.5 * (low + high);
        parameters.volatility = middle;
        const Real value = detail::price_prevalidated(option, parameters);
        if (std::abs(value - price) < 1e-11 || high - low < 1e-13) {
            return middle;
        }
        if (value > price) {
            high = middle;
        } else {
            low = middle;
        }
    }
    return 0.5 * (low + high);
}

} // namespace quantrisk::fast
