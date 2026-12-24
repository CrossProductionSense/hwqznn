#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "quantrisk/core/types.hpp"
#include "quantrisk/pricing/instrument.hpp"

/// The batch surface: structure-of-arrays views, a fixed-block parallel schedule, and
/// results that are bitwise identical at any thread count.
///
/// Three rules hold throughout, and each exists because the obvious alternative is wrong:
///
///   * **No formula lives here.** Every kernel calls the scalar pricer the rest of the
///     library already tests. A second copy of Black-Scholes optimised for arrays is a
///     second thing to be wrong, and the batch/scalar agreement tests would have nothing
///     to compare if both came from the same expression.
///   * **The schedule does not depend on the machine.** Work is cut into fixed blocks of
///     `kBlockPaths` (or `kBlockOptions`) chosen by index, not by `size / threads`; threads
///     pull the next unfinished block from an atomic counter. A different core count
///     changes who does a block, never which arithmetic happens in it.
///   * **Reductions happen in block order.** A stochastic kernel stores one partial per
///     block and sums them in index order afterwards, so floating-point addition sees the
///     same sequence at one thread and at sixteen. Reducing inside the worker would make
///     the result depend on completion order -- reproducible only by accident.
namespace quantrisk::fast {

/// One pricing record per element, stored as parallel arrays.
///
/// The pointers are non-owning and every array must hold `size` contiguous elements; the
/// caller keeps them alive for the duration of the call. This is the layout a NumPy array
/// from `numpy.ascontiguousarray` already has, so the binding copies nothing.
struct OptionBatchView {
    const Real *spot = nullptr;
    const Real *strike = nullptr;
    const Real *rate = nullptr;
    const Real *dividend = nullptr;
    const Real *volatility = nullptr;
    const Real *maturity = nullptr;
    const std::uint8_t *is_call = nullptr; ///< 1 prices a call, 0 a put
    std::size_t size = 0;

    [[nodiscard]] bool well_formed() const;
};

/// Price and the five analytic Greeks, one array per field.
struct GreeksBatch {
    std::vector<Real> price;
    std::vector<Real> delta;
    std::vector<Real> gamma;
    std::vector<Real> vega;
    std::vector<Real> theta;
    std::vector<Real> rho;

    explicit GreeksBatch(std::size_t size);
    [[nodiscard]] std::size_t size() const { return price.size(); }
};

/// Block sizes. An option costs tens of nanoseconds, so its block is small: at 4096 a
/// ten-thousand-record book only produced three blocks, and three blocks can only occupy
/// three threads however many cores the machine has. A path costs a normal draw and an
/// exponential, so its block is larger and the per-block RNG seeding is amortised.
inline constexpr std::size_t kBlockOptions = 256;
inline constexpr Count kBlockPaths = 65536;

/// Threads the kernels will use when asked for `0`, i.e. "whatever this machine has".
[[nodiscard]] std::size_t default_threads();

/// Price and Greeks for every record, in parallel over fixed blocks.
// python: internal -- no binding: the NumPy path fills caller-owned arrays instead, and a
// second name that allocates would be a second thing the surface guard has to reconcile.
[[nodiscard]] GreeksBatch greeks_batch_owned(const OptionBatchView &view, std::size_t threads = 0);

/// The same kernel writing into caller-owned arrays, which is what the binding uses so a
/// NumPy array is filled in place and never copied out of a `std::vector`.
///
/// Every output pointer must address `view.size` elements. `greeks_batch` is the owning
/// wrapper around this function, not a second implementation.
// python: internal -- the kernel behind `fast.greeks_batch`, which owns the output arrays.
// Returns the number of records written, so an ignored return is a compile warning rather
// than a silent short write.
[[nodiscard]] std::size_t greeks_batch_into(const OptionBatchView &view, Real *price, Real *delta,
                                            Real *gamma, Real *vega, Real *theta, Real *rho,
                                            std::size_t threads = 0);

/// Prices only, for callers that do not need the Greeks.
// python: internal -- no binding: `fast.price_batch` returns the NumPy array directly.
[[nodiscard]] std::vector<Real> price_batch_owned(const OptionBatchView &view,
                                                  std::size_t threads = 0);

/// Prices only, into caller-owned memory.
// python: internal -- the kernel behind `fast.price_batch`, which owns the output array.
[[nodiscard]] std::size_t price_batch_into(const OptionBatchView &view, Real *out,
                                           std::size_t threads = 0);

/// Terminal levels of a geometric Brownian motion, `paths` of them, written in index order.
///
/// The generator is seeded per block from `(seed, block)` through SplitMix64, so the value
/// at index `i` is a function of `(seed, i)` and not of how the work was scheduled.
// python: internal -- no binding: `fast.simulate_terminal` returns the NumPy array directly.
[[nodiscard]] std::vector<Real> simulate_terminal_owned(const MarketParams &market, Count paths,
                                                        Seed seed, std::size_t threads = 0);

/// The same simulation into caller-owned memory.
// python: internal -- the kernel behind `fast.simulate_terminal`.
[[nodiscard]] std::size_t simulate_terminal_into(const MarketParams &market, Real *out, Count paths,
                                                 Seed seed, std::size_t threads = 0);

/// One Monte Carlo estimate with its own standard error, computed over fixed blocks.
struct ParallelEstimate {
    Real price = 0.0;
    Real standard_error = 0.0;
    Real sample_variance = 0.0;
    Count paths = 0;
    Count blocks = 0;
    Seed seed = 0;
    std::size_t threads = 0;
};

/// European price from exact terminal draws: no discretisation bias, only sampling error.
[[nodiscard]] ParallelEstimate price_european_parallel(const EuropeanOption &option,
                                                       const MarketParams &market, Count paths,
                                                       Seed seed, std::size_t threads = 0);

/// Per-leg analytic Greeks aggregated into one portfolio exposure.
struct PortfolioGreeks {
    Real delta = 0.0;
    Real gamma = 0.0;
    Real vega = 0.0;
    Real theta = 0.0;
    Real rho = 0.0;
    Real value = 0.0;
    Real delta_notional = 0.0; ///< sum of quantity * spot * delta, in currency
};

/// Aggregate `quantity * greek` across legs; `quantity` is negative for a short leg.
[[nodiscard]] PortfolioGreeks aggregate_greeks(const GreeksBatch &batch,
                                               const std::vector<Real> &quantity,
                                               const std::vector<Real> &spot);

} // namespace quantrisk::fast
