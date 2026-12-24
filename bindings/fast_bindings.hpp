#pragma once

#include <cstdint>

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

/// Implementations of the batch surface live in `fast_bindings.cpp`; the registration
/// statements live in `python_bindings.cpp`.
///
/// The split is not stylistic. `tests/python/test_extension_surface_parity.py` treats that
/// file as the contract and parses every `name.def("...")` statement out of it, so a
/// submodule registered elsewhere is invisible to the guard and reads as API the repository
/// does not declare. Implementations stay separate because this is the only translation unit
/// that includes NumPy.
namespace quantrisk::bindings {

pybind11::array_t<double> price_batch(const pybind11::object &spot, const pybind11::object &strike,
                                      const pybind11::object &rate,
                                      const pybind11::object &dividend,
                                      const pybind11::object &volatility,
                                      const pybind11::object &maturity,
                                      const pybind11::object &is_call, std::size_t threads);

pybind11::dict greeks_batch(const pybind11::object &spot, const pybind11::object &strike,
                            const pybind11::object &rate, const pybind11::object &dividend,
                            const pybind11::object &volatility, const pybind11::object &maturity,
                            const pybind11::object &is_call, std::size_t threads);

pybind11::array_t<double> simulate_terminal(double spot, double rate, double dividend,
                                            double volatility, double maturity, std::int64_t paths,
                                            std::uint64_t seed, std::size_t threads);

pybind11::dict price_european_parallel(double spot, double strike, double rate, double dividend,
                                       double volatility, double maturity, bool is_call,
                                       std::int64_t paths, std::uint64_t seed, std::size_t threads);

double heston_price(double spot, double strike, double rate, double dividend,
                    double initial_variance, double kappa, double theta, double xi, double rho,
                    double maturity, bool is_call);

pybind11::array_t<double> heston_price_batch(const pybind11::object &strikes, double spot,
                                             double rate, double dividend, double initial_variance,
                                             double kappa, double theta, double xi, double rho,
                                             double maturity, bool is_call, std::size_t threads);

pybind11::array_t<double>
implied_volatility_batch(const pybind11::object &prices, const pybind11::object &spots,
                         const pybind11::object &strikes, const pybind11::object &rates,
                         const pybind11::object &dividends, const pybind11::object &maturities,
                         const pybind11::object &is_call);

pybind11::dict aggregate_greeks(const pybind11::object &price, const pybind11::object &delta,
                                const pybind11::object &gamma, const pybind11::object &vega,
                                const pybind11::object &theta, const pybind11::object &rho,
                                const pybind11::object &quantity, const pybind11::object &spot);

} // namespace quantrisk::bindings
