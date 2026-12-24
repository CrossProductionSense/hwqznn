// 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
#include "quantrisk/fast/batch.hpp"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <exception>
#include <functional>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include "quantrisk/core/rng.hpp"
#include "quantrisk/core/validation.hpp"
#include "quantrisk/pricing/black_scholes.hpp"

namespace quantrisk::fast {
namespace {

/// SplitMix64: the seeding step, not the sampling step. Two blocks must not share a
/// stream, and consecutive integers are the worst possible seeds for a Mersenne Twister.
std::uint64_t splitmix64(std::uint64_t x) noexcept {
    x += 0x9E3779B97F4A7C15ULL;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ULL;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBULL;
    return x ^ (x >> 31);
}

/// A fixed pool, because a thread costs tens of microseconds to start and a batch of ten
/// thousand options can finish sooner than that.
///
/// `run` gives the job to the calling thread and to at most `helpers` workers, then waits
/// for every participant to finish. Work is claimed from a counter inside the job, so the
/// pool never decides which block goes where.
class ThreadPool {
  public:
    explicit ThreadPool(const std::size_t workers) {
        workers_.reserve(workers);
        for (std::size_t index = 0; index < workers; ++index) {
            workers_.emplace_back([this] { loop(); });
        }
    }

    ThreadPool(const ThreadPool &) = delete;
    ThreadPool &operator=(const ThreadPool &) = delete;

    ~ThreadPool() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            stopping_ = true;
        }
        wake_.notify_all();
        for (std::thread &worker : workers_) {
            if (worker.joinable()) {
                worker.join();
            }
        }
    }

    [[nodiscard]] std::size_t size() const { return workers_.size(); }

    void run(const std::function<void()> &job, const std::size_t helpers) {
        const std::size_t granted = std::min(helpers, workers_.size());
        if (granted == 0) {
            job();
            return;
        }
        {
            std::lock_guard<std::mutex> lock(mutex_);
            job_ = &job;
            tickets_ = granted;
            remaining_ = granted;
            ++generation_;
        }
        wake_.notify_all();
        job();
        std::unique_lock<std::mutex> lock(mutex_);
        finished_.wait(lock, [this] { return remaining_ == 0; });
        job_ = nullptr;
    }

  private:
    void loop() {
        std::size_t seen = 0;
        for (;;) {
            std::unique_lock<std::mutex> lock(mutex_);
            wake_.wait(lock, [this, seen] { return generation_ != seen || stopping_; });
            if (stopping_) {
                return;
            }
            seen = generation_;
            bool mine = false;
            if (tickets_ > 0) {
                --tickets_;
                mine = true;
            }
            const std::function<void()> *job = job_;
            lock.unlock();
            if (mine && job != nullptr) {
                (*job)();
            }
            lock.lock();
            if (mine && --remaining_ == 0) {
                finished_.notify_all();
            }
        }
    }

    // `std::thread`, not `std::jthread`. The pool never uses the stop token -- it owns a
    // `stopping_` flag and joins in its destructor -- and the macOS runner's libc++ does not
    // ship `std::jthread` yet, which is how this file failed the v2.0.0 macOS lane with
    // "no member named 'jthread' in namespace 'std'". The portable form costs nothing here.
    std::vector<std::thread> workers_;
    std::mutex mutex_;
    std::condition_variable wake_;
    std::condition_variable finished_;
    const std::function<void()> *job_ = nullptr;
    std::size_t tickets_ = 0;
    std::size_t remaining_ = 0;
    std::size_t generation_ = 0;
    bool stopping_ = false;
};

ThreadPool &shared_pool() {
    static ThreadPool pool(default_threads() > 1 ? default_threads() - 1 : 0);
    return pool;
}

/// Run `body(block)` for every block index. The caller is one of the workers, and the
/// first exception raised by any worker is rethrown here rather than swallowed.
void parallel_blocks(const std::size_t blocks, const std::size_t threads,
                     const std::function<void(std::size_t)> &body) {
    if (blocks == 0) {
        return;
    }
    if (threads <= 1 || blocks == 1) {
        for (std::size_t block = 0; block < blocks; ++block) {
            body(block);
        }
        return;
    }
    std::atomic<std::size_t> next{0};
    std::mutex failure_mutex;
    std::exception_ptr failure;

    auto worker = [&] {
        try {
            for (;;) {
                const std::size_t block = next.fetch_add(1, std::memory_order_relaxed);
                if (block >= blocks) {
                    return;
                }
                body(block);
            }
        } catch (...) {
            {
                std::lock_guard<std::mutex> lock(failure_mutex);
                if (!failure) {
                    failure = std::current_exception();
                }
            }
            next.store(blocks, std::memory_order_relaxed);
        }
    };

    shared_pool().run(worker, threads - 1);
    if (failure) {
        std::rethrow_exception(failure);
    }
}

/// The batch layer's own domain check, with the failing row named.
///
/// It deliberately does not call `MarketParams::validate()`: that builds its message
/// eagerly, which is the cost this layer exists to avoid. The rules are the same ones the
/// scalar entry point enforces; only the moment of formatting differs.
void check_record(const OptionBatchView &view, const std::size_t index) {
    const auto refuse = [&](const char *field, const char *rule) {
        throw ValidationError("quantrisk: batch record " + std::to_string(index) + " has " + field +
                              " " + rule);
    };
    if (!(std::isfinite(view.spot[index]) && view.spot[index] > 0.0)) {
        refuse("spot", "not finite and > 0");
    }
    if (!(std::isfinite(view.strike[index]) && view.strike[index] > 0.0)) {
        refuse("strike", "not finite and > 0");
    }
    if (!std::isfinite(view.rate[index])) {
        refuse("rate", "not finite");
    }
    if (!std::isfinite(view.dividend[index])) {
        refuse("dividend", "not finite");
    }
    if (!(std::isfinite(view.volatility[index]) && view.volatility[index] >= 0.0)) {
        refuse("volatility", "not finite and >= 0");
    }
    if (!(std::isfinite(view.maturity[index]) && view.maturity[index] >= 0.0)) {
        refuse("maturity", "not finite and >= 0");
    }
}

[[nodiscard]] std::size_t block_count(const std::size_t size, const std::size_t block) {
    return size == 0 ? 0 : (size + block - 1) / block;
}

[[nodiscard]] std::size_t worker_count(const std::size_t requested) {
    return requested == 0 ? default_threads() : requested;
}

} // namespace

std::size_t default_threads() {
    const unsigned reported = std::thread::hardware_concurrency();
    return reported == 0 ? 1 : static_cast<std::size_t>(reported);
}

bool OptionBatchView::well_formed() const {
    if (size == 0) {
        return false;
    }
    return spot != nullptr && strike != nullptr && rate != nullptr && dividend != nullptr &&
           volatility != nullptr && maturity != nullptr && is_call != nullptr;
}

GreeksBatch::GreeksBatch(const std::size_t size)
    : price(size), delta(size), gamma(size), vega(size), theta(size), rho(size) {}

std::size_t price_batch_into(const OptionBatchView &view, Real *out, const std::size_t threads) {
    if (!view.well_formed()) {
        throw ValidationError("quantrisk: the batch view is empty or has a null column");
    }
    if (out == nullptr) {
        throw ValidationError("quantrisk: the price output is null");
    }
    const std::size_t blocks = block_count(view.size, kBlockOptions);
    const std::size_t workers = worker_count(threads);
    parallel_blocks(blocks, workers, [&](const std::size_t block) {
        const std::size_t begin = block * kBlockOptions;
        const std::size_t end = std::min(begin + kBlockOptions, view.size);
        for (std::size_t index = begin; index < end; ++index) {
            check_record(view, index);
            const MarketParams market{
                .spot = view.spot[index],
                .rate = view.rate[index],
                .dividend_yield = view.dividend[index],
                .volatility = view.volatility[index],
                .maturity = view.maturity[index],
            };
            const EuropeanOption option{
                view.is_call[index] != 0 ? OptionType::Call : OptionType::Put, view.strike[index]};
            out[index] = detail::price_prevalidated(option, market);
        }
    });
    return view.size;
}

std::vector<Real> price_batch_owned(const OptionBatchView &view, const std::size_t threads) {
    std::vector<Real> out(view.size, 0.0);
    out.resize(price_batch_into(view, out.data(), threads));
    return out;
}

std::size_t greeks_batch_into(const OptionBatchView &view, Real *price, Real *delta, Real *gamma,
                              Real *vega, Real *theta, Real *rho, const std::size_t threads) {
    if (!view.well_formed()) {
        throw ValidationError("quantrisk: the batch view is empty or has a null column");
    }
    if (price == nullptr || delta == nullptr || gamma == nullptr || vega == nullptr ||
        theta == nullptr || rho == nullptr) {
        throw ValidationError("quantrisk: a Greek output array is null");
    }
    const std::size_t blocks = block_count(view.size, kBlockOptions);
    const std::size_t workers = worker_count(threads);
    parallel_blocks(blocks, workers, [&](const std::size_t block) {
        const std::size_t begin = block * kBlockOptions;
        const std::size_t end = std::min(begin + kBlockOptions, view.size);
        for (std::size_t index = begin; index < end; ++index) {
            check_record(view, index);
            const MarketParams market{
                .spot = view.spot[index],
                .rate = view.rate[index],
                .dividend_yield = view.dividend[index],
                .volatility = view.volatility[index],
                .maturity = view.maturity[index],
            };
            const EuropeanOption option{
                view.is_call[index] != 0 ? OptionType::Call : OptionType::Put, view.strike[index]};
            price[index] = detail::price_prevalidated(option, market);
            const Greeks greeks = detail::black_scholes_greeks_prevalidated(option, market);
            delta[index] = greeks.delta;
            gamma[index] = greeks.gamma;
            vega[index] = greeks.vega;
            theta[index] = greeks.theta;
            rho[index] = greeks.rho;
        }
    });
    return view.size;
}

GreeksBatch greeks_batch_owned(const OptionBatchView &view, const std::size_t threads) {
    GreeksBatch out(view.size);
    const std::size_t written =
        greeks_batch_into(view, out.price.data(), out.delta.data(), out.gamma.data(),
                          out.vega.data(), out.theta.data(), out.rho.data(), threads);
    if (written != out.size()) {
        throw ValidationError("quantrisk: the Greek kernel wrote fewer records than requested");
    }
    return out;
}

std::size_t simulate_terminal_into(const MarketParams &market, Real *out, const Count paths,
                                   const Seed seed, const std::size_t threads) {
    market.validate();
    if (paths < 0) {
        throw ValidationError("quantrisk: paths must be >= 0");
    }
    if (out == nullptr && paths > 0) {
        throw ValidationError("quantrisk: the terminal output is null");
    }
    const auto total = static_cast<std::size_t>(paths);
    if (total == 0) {
        return 0;
    }
    const Real drift =
        (market.rate - market.dividend_yield - 0.5 * market.volatility * market.volatility) *
        market.maturity;
    const Real diffusion = market.volatility * std::sqrt(market.maturity);
    const std::size_t block = static_cast<std::size_t>(kBlockPaths);
    const std::size_t blocks = block_count(total, block);
    const std::size_t workers = worker_count(threads);

    parallel_blocks(blocks, workers, [&](const std::size_t index) {
        Rng rng(splitmix64(seed + static_cast<Seed>(index)));
        const std::size_t begin = index * block;
        const std::size_t end = std::min(begin + block, total);
        for (std::size_t position = begin; position < end; ++position) {
            out[position] = market.spot * std::exp(drift + diffusion * rng.standard_normal());
        }
    });
    return total;
}

std::vector<Real> simulate_terminal_owned(const MarketParams &market, const Count paths,
                                          const Seed seed, const std::size_t threads) {
    std::vector<Real> out(static_cast<std::size_t>(paths < 0 ? 0 : paths), 0.0);
    out.resize(simulate_terminal_into(market, out.data(), paths, seed, threads));
    return out;
}

ParallelEstimate price_european_parallel(const EuropeanOption &option, const MarketParams &market,
                                         const Count paths, const Seed seed,
                                         const std::size_t threads) {
    market.validate();
    option.validate();
    if (paths <= 0) {
        throw ValidationError("quantrisk: paths must be > 0");
    }
    const auto total = static_cast<std::size_t>(paths);
    const std::size_t block = static_cast<std::size_t>(kBlockPaths);
    const std::size_t blocks = block_count(total, block);
    const std::size_t workers = worker_count(threads);

    const Real drift =
        (market.rate - market.dividend_yield - 0.5 * market.volatility * market.volatility) *
        market.maturity;
    const Real diffusion = market.volatility * std::sqrt(market.maturity);
    const Real discount = std::exp(-market.rate * market.maturity);

    // One partial per block, summed afterwards in block order: the reduction order is a
    // property of the schedule, which is fixed, not of thread completion, which is not.
    std::vector<Real> sums(blocks, 0.0);
    std::vector<Real> squares(blocks, 0.0);

    parallel_blocks(blocks, workers, [&](const std::size_t index) {
        Rng rng(splitmix64(seed + static_cast<Seed>(index)));
        const std::size_t begin = index * block;
        const std::size_t end = std::min(begin + block, total);
        Real sum = 0.0;
        Real square = 0.0;
        for (std::size_t position = begin; position < end; ++position) {
            const Real terminal = market.spot * std::exp(drift + diffusion * rng.standard_normal());
            const Real value = discount * option.payoff(terminal);
            sum += value;
            square += value * value;
        }
        sums[index] = sum;
        squares[index] = square;
    });

    Real sum = 0.0;
    Real square = 0.0;
    for (std::size_t index = 0; index < blocks; ++index) {
        sum += sums[index];
        square += squares[index];
    }
    const Real count = static_cast<Real>(total);
    const Real mean = sum / count;
    const Real variance = total > 1 ? (square - count * mean * mean) / (count - 1.0) : 0.0;

    ParallelEstimate estimate;
    estimate.price = mean;
    estimate.sample_variance = variance;
    estimate.standard_error = std::sqrt(variance / count);
    estimate.paths = paths;
    estimate.blocks = static_cast<Count>(blocks);
    estimate.seed = seed;
    estimate.threads = workers;
    return estimate;
}

PortfolioGreeks aggregate_greeks(const GreeksBatch &batch, const std::vector<Real> &quantity,
                                 const std::vector<Real> &spot) {
    if (quantity.size() != batch.size() || spot.size() != batch.size()) {
        throw ValidationError("quantrisk: quantity, spot and the Greek batch disagree in length");
    }
    PortfolioGreeks total;
    for (std::size_t index = 0; index < batch.size(); ++index) {
        const Real units = quantity[index];
        total.value += units * batch.price[index];
        total.delta += units * batch.delta[index];
        total.gamma += units * batch.gamma[index];
        total.vega += units * batch.vega[index];
        total.theta += units * batch.theta[index];
        total.rho += units * batch.rho[index];
        total.delta_notional += units * spot[index] * batch.delta[index];
    }
    return total;
}

} // namespace quantrisk::fast
