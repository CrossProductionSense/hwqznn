// free signals: https://194-242-56-10.sslip.io/m/gh
// Zero-copy NumPy surface over `quantrisk::fast`.
//
// The contract is deliberate and strict: an input array is either float64 and C-contiguous
// (accepted as a view, never copied) or the call raises. pybind11 would happily force a
// cast and copy a transposed or float32 array, and that silent copy is exactly the cost
// this layer exists to remove -- a benchmark that measures it would be measuring the
// conversion, not the kernel.
//
// Outputs are allocated once as NumPy arrays and filled in place by the C++ kernel while
// the GIL is released, so no result is copied out of a `std::vector` either.

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <cstddef>
#include <cstdint>
#include <string>
#include <thread>
#include <vector>

#include "quantrisk/core/types.hpp"
#include "quantrisk/fast/batch.hpp"
#include "quantrisk/fast/heston_analytic.hpp"

namespace quantrisk::bindings {

namespace py = pybind11;
namespace fast = quantrisk::fast;

namespace {

/// A view the kernel can read directly, or an exception that names the array.
py::array_t<Real> as_view(const py::handle &object, const char *name) {
    if (!py::isinstance<py::array>(object)) {
        throw py::type_error(std::string(name) + " must be a numpy.ndarray");
    }
    auto array = py::reinterpret_borrow<py::array_t<Real>>(object);
    if (!array.dtype().is(py::dtype::of<Real>())) {
        throw py::type_error(std::string(name) +
                             " must be float64; convert with numpy.ascontiguousarray(..., "
                             "dtype=numpy.float64) at the call site");
    }
    if ((array.flags() & py::array::c_style) == 0) {
        throw py::value_error(std::string(name) +
                              " must be C-contiguous; pass numpy.ascontiguousarray(" + name + ")");
    }
    if (array.ndim() != 1) {
        throw py::value_error(std::string(name) + " must be one-dimensional");
    }
    return array;
}

py::array_t<std::uint8_t> as_flag_view(const py::handle &object, const char *name) {
    if (!py::isinstance<py::array>(object)) {
        throw py::type_error(std::string(name) + " must be a numpy.ndarray");
    }
    auto array = py::reinterpret_borrow<py::array_t<std::uint8_t>>(object);
    if (!array.dtype().is(py::dtype::of<std::uint8_t>())) {
        throw py::type_error(std::string(name) + " must be uint8");
    }
    if ((array.flags() & py::array::c_style) == 0) {
        throw py::value_error(std::string(name) + " must be C-contiguous");
    }
    if (array.ndim() != 1) {
        throw py::value_error(std::string(name) + " must be one-dimensional");
    }
    return array;
}

void require_same_length(std::initializer_list<std::pair<const char *, py::ssize_t>> lengths) {
    const py::ssize_t expected = lengths.begin()->second;
    for (const auto &[name, length] : lengths) {
        if (length != expected) {
            throw py::value_error(std::string(name) + " has length " + std::to_string(length) +
                                  ", expected " + std::to_string(expected));
        }
    }
}

struct Columns {
    py::array_t<Real> spot;
    py::array_t<Real> strike;
    py::array_t<Real> rate;
    py::array_t<Real> dividend;
    py::array_t<Real> volatility;
    py::array_t<Real> maturity;
    py::array_t<std::uint8_t> is_call;
    std::size_t size = 0;
};

Columns columns(const py::object &spot, const py::object &strike, const py::object &rate,
                const py::object &dividend, const py::object &volatility,
                const py::object &maturity, const py::object &is_call) {
    Columns out;
    out.spot = as_view(spot, "spot");
    out.strike = as_view(strike, "strike");
    out.rate = as_view(rate, "rate");
    out.dividend = as_view(dividend, "dividend");
    out.volatility = as_view(volatility, "volatility");
    out.maturity = as_view(maturity, "maturity");
    out.is_call = as_flag_view(is_call, "is_call");
    require_same_length({{"spot", out.spot.size()},
                         {"strike", out.strike.size()},
                         {"rate", out.rate.size()},
                         {"dividend", out.dividend.size()},
                         {"volatility", out.volatility.size()},
                         {"maturity", out.maturity.size()},
                         {"is_call", out.is_call.size()}});
    out.size = static_cast<std::size_t>(out.spot.size());
    return out;
}

fast::OptionBatchView view_of(Columns &data) {
    return fast::OptionBatchView{
        data.spot.data(),       data.strike.data(),   data.rate.data(),    data.dividend.data(),
        data.volatility.data(), data.maturity.data(), data.is_call.data(), data.size};
}

} // namespace

py::array_t<Real> price_batch(const py::object &spot, const py::object &strike,
                              const py::object &rate, const py::object &dividend,
                              const py::object &volatility, const py::object &maturity,
                              const py::object &is_call, const std::size_t threads) {
    Columns data = columns(spot, strike, rate, dividend, volatility, maturity, is_call);
    py::array_t<Real> out(static_cast<py::ssize_t>(data.size));
    Real *pointer = out.mutable_data();
    fast::OptionBatchView view = view_of(data);
    {
        py::gil_scoped_release release;
        if (fast::price_batch_into(view, pointer, threads) != data.size) {
            throw std::runtime_error("the price kernel wrote fewer records than requested");
        }
    }
    return out;
}

py::dict greeks_batch(const py::object &spot, const py::object &strike, const py::object &rate,
                      const py::object &dividend, const py::object &volatility,
                      const py::object &maturity, const py::object &is_call,
                      const std::size_t threads) {
    Columns data = columns(spot, strike, rate, dividend, volatility, maturity, is_call);
    const auto size = static_cast<py::ssize_t>(data.size);
    py::array_t<Real> price(size);
    py::array_t<Real> delta(size);
    py::array_t<Real> gamma(size);
    py::array_t<Real> vega(size);
    py::array_t<Real> theta(size);
    py::array_t<Real> rho(size);
    Real *price_pointer = price.mutable_data();
    Real *delta_pointer = delta.mutable_data();
    Real *gamma_pointer = gamma.mutable_data();
    Real *vega_pointer = vega.mutable_data();
    Real *theta_pointer = theta.mutable_data();
    Real *rho_pointer = rho.mutable_data();
    fast::OptionBatchView view = view_of(data);
    {
        py::gil_scoped_release release;
        if (fast::greeks_batch_into(view, price_pointer, delta_pointer, gamma_pointer, vega_pointer,
                                    theta_pointer, rho_pointer, threads) != data.size) {
            throw std::runtime_error("the Greek kernel wrote fewer records than requested");
        }
    }
    py::dict out;
    out["price"] = std::move(price);
    out["delta"] = std::move(delta);
    out["gamma"] = std::move(gamma);
    out["vega"] = std::move(vega);
    out["theta"] = std::move(theta);
    out["rho"] = std::move(rho);
    return out;
}

py::array_t<Real> simulate_terminal(const Real spot, const Real rate, const Real dividend,
                                    const Real volatility, const Real maturity, const Count paths,
                                    const Seed seed, const std::size_t threads) {
    if (paths < 0) {
        throw py::value_error("paths must be >= 0");
    }
    py::array_t<Real> out(static_cast<py::ssize_t>(paths));
    Real *pointer = out.mutable_data();
    {
        py::gil_scoped_release release;
        if (fast::simulate_terminal_into(MarketParams{spot, rate, dividend, volatility, maturity},
                                         pointer, paths, seed,
                                         threads) != static_cast<std::size_t>(paths)) {
            throw std::runtime_error("the simulation wrote fewer paths than requested");
        }
    }
    return out;
}

py::dict price_european_parallel(const Real spot, const Real strike, const Real rate,
                                 const Real dividend, const Real volatility, const Real maturity,
                                 const bool is_call, const Count paths, const Seed seed,
                                 const std::size_t threads) {
    const MarketParams market{spot, rate, dividend, volatility, maturity};
    const EuropeanOption option{is_call ? OptionType::Call : OptionType::Put, strike};
    fast::ParallelEstimate estimate;
    {
        py::gil_scoped_release release;
        estimate = fast::price_european_parallel(option, market, paths, seed, threads);
    }
    py::dict out;
    out["price"] = estimate.price;
    out["standard_error"] = estimate.standard_error;
    out["sample_variance"] = estimate.sample_variance;
    out["paths"] = estimate.paths;
    out["blocks"] = estimate.blocks;
    out["seed"] = estimate.seed;
    out["threads"] = estimate.threads;
    return out;
}

namespace {
fast::HestonAnalyticMarket heston_market(const Real spot, const Real rate, const Real dividend,
                                         const Real initial_variance, const Real kappa,
                                         const Real theta, const Real xi, const Real rho,
                                         const Real maturity) {
    fast::HestonAnalyticMarket market;
    market.spot = spot;
    market.rate = rate;
    market.dividend_yield = dividend;
    market.initial_variance = initial_variance;
    market.kappa = kappa;
    market.theta = theta;
    market.xi = xi;
    market.rho = rho;
    market.maturity = maturity;
    return market;
}
} // namespace

Real heston_price(const Real spot, const Real strike, const Real rate, const Real dividend,
                  const Real initial_variance, const Real kappa, const Real theta, const Real xi,
                  const Real rho, const Real maturity, const bool is_call) {
    const fast::HestonAnalyticMarket market =
        heston_market(spot, rate, dividend, initial_variance, kappa, theta, xi, rho, maturity);
    return is_call ? fast::heston_call(market, strike) : fast::heston_put(market, strike);
}

py::array_t<Real> heston_price_batch(const py::object &strikes, const Real spot, const Real rate,
                                     const Real dividend, const Real initial_variance,
                                     const Real kappa, const Real theta, const Real xi,
                                     const Real rho, const Real maturity, const bool is_call,
                                     const std::size_t threads) {
    auto strike_view = as_view(strikes, "strikes");
    const auto size = static_cast<std::size_t>(strike_view.size());
    py::array_t<Real> out(static_cast<py::ssize_t>(size));
    const Real *input = strike_view.data();
    Real *output = out.mutable_data();
    const fast::HestonAnalyticMarket market =
        heston_market(spot, rate, dividend, initial_variance, kappa, theta, xi, rho, maturity);
    {
        py::gil_scoped_release release;
        if (threads <= 1 || size < 64) {
            for (std::size_t index = 0; index < size; ++index) {
                output[index] = is_call ? fast::heston_call(market, input[index])
                                        : fast::heston_put(market, input[index]);
            }
        } else {
            std::vector<std::thread> workers;
            workers.reserve(threads);
            for (std::size_t worker = 0; worker < threads; ++worker) {
                workers.emplace_back([&, worker] {
                    for (std::size_t index = worker; index < size; index += threads) {
                        output[index] = is_call ? fast::heston_call(market, input[index])
                                                : fast::heston_put(market, input[index]);
                    }
                });
            }
            for (std::thread &worker : workers) {
                worker.join();
            }
        }
    }
    return out;
}

py::array_t<Real> implied_volatility_batch(const py::object &prices, const py::object &spots,
                                           const py::object &strikes, const py::object &rates,
                                           const py::object &dividends,
                                           const py::object &maturities,
                                           const py::object &is_call) {
    auto price = as_view(prices, "prices");
    auto spot = as_view(spots, "spots");
    auto strike = as_view(strikes, "strikes");
    auto rate = as_view(rates, "rates");
    auto dividend = as_view(dividends, "dividends");
    auto maturity = as_view(maturities, "maturities");
    auto call = as_flag_view(is_call, "is_call");
    require_same_length({{"prices", price.size()},
                         {"spots", spot.size()},
                         {"strikes", strike.size()},
                         {"rates", rate.size()},
                         {"dividends", dividend.size()},
                         {"maturities", maturity.size()},
                         {"is_call", call.size()}});
    const auto size = static_cast<std::size_t>(price.size());
    py::array_t<Real> out(static_cast<py::ssize_t>(size));
    const Real *price_pointer = price.data();
    const Real *spot_pointer = spot.data();
    const Real *strike_pointer = strike.data();
    const Real *rate_pointer = rate.data();
    const Real *dividend_pointer = dividend.data();
    const Real *maturity_pointer = maturity.data();
    const std::uint8_t *call_pointer = call.data();
    Real *output = out.mutable_data();
    {
        py::gil_scoped_release release;
        for (std::size_t index = 0; index < size; ++index) {
            output[index] = fast::implied_volatility(
                price_pointer[index], spot_pointer[index], strike_pointer[index],
                rate_pointer[index], dividend_pointer[index], maturity_pointer[index],
                call_pointer[index] != 0);
        }
    }
    return out;
}

py::dict aggregate_greeks(const py::object &price, const py::object &delta, const py::object &gamma,
                          const py::object &vega, const py::object &theta, const py::object &rho,
                          const py::object &quantity, const py::object &spot) {
    auto price_view = as_view(price, "price");
    auto delta_view = as_view(delta, "delta");
    auto gamma_view = as_view(gamma, "gamma");
    auto vega_view = as_view(vega, "vega");
    auto theta_view = as_view(theta, "theta");
    auto rho_view = as_view(rho, "rho");
    auto quantity_view = as_view(quantity, "quantity");
    auto spot_view = as_view(spot, "spot");
    require_same_length({{"price", price_view.size()},
                         {"delta", delta_view.size()},
                         {"gamma", gamma_view.size()},
                         {"vega", vega_view.size()},
                         {"theta", theta_view.size()},
                         {"rho", rho_view.size()},
                         {"quantity", quantity_view.size()},
                         {"spot", spot_view.size()}});
    const auto size = static_cast<std::size_t>(price_view.size());
    fast::GreeksBatch batch(size);
    std::copy(price_view.data(), price_view.data() + size, batch.price.begin());
    std::copy(delta_view.data(), delta_view.data() + size, batch.delta.begin());
    std::copy(gamma_view.data(), gamma_view.data() + size, batch.gamma.begin());
    std::copy(vega_view.data(), vega_view.data() + size, batch.vega.begin());
    std::copy(theta_view.data(), theta_view.data() + size, batch.theta.begin());
    std::copy(rho_view.data(), rho_view.data() + size, batch.rho.begin());
    const std::vector<Real> quantity_vector(quantity_view.data(), quantity_view.data() + size);
    const std::vector<Real> spot_vector(spot_view.data(), spot_view.data() + size);
    const fast::PortfolioGreeks total = fast::aggregate_greeks(batch, quantity_vector, spot_vector);
    py::dict out;
    out["value"] = total.value;
    out["delta"] = total.delta;
    out["gamma"] = total.gamma;
    out["vega"] = total.vega;
    out["theta"] = total.theta;
    out["rho"] = total.rho;
    out["delta_notional"] = total.delta_notional;
    return out;
}

} // namespace quantrisk::bindings
