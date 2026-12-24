// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <cmath>
#include <cstring>
#include <vector>

#include "quantrisk/core/rng.hpp"
#include "quantrisk/core/types.hpp"
#include "quantrisk/fast/batch.hpp"
#include "quantrisk/fast/heston_analytic.hpp"
#include "quantrisk/pricing/black_scholes.hpp"
#include "quantrisk/stochastic/heston.hpp"

using Catch::Approx;
using quantrisk::EuropeanOption;
using quantrisk::Greeks;
using quantrisk::MarketParams;
using quantrisk::OptionType;
using quantrisk::Real;

namespace {

struct Records {
    std::vector<Real> spot;
    std::vector<Real> strike;
    std::vector<Real> rate;
    std::vector<Real> dividend;
    std::vector<Real> volatility;
    std::vector<Real> maturity;
    std::vector<std::uint8_t> is_call;

    explicit Records(const std::size_t size) { reserve(size); }

    void reserve(const std::size_t size) {
        spot.reserve(size);
        strike.reserve(size);
        rate.reserve(size);
        dividend.reserve(size);
        volatility.reserve(size);
        maturity.reserve(size);
        is_call.reserve(size);
    }

    void add(const Real spot_level, const Real strike_level, const Real rate_level,
             const Real dividend_level, const Real volatility_level, const Real maturity_level,
             const bool call) {
        spot.push_back(spot_level);
        strike.push_back(strike_level);
        rate.push_back(rate_level);
        dividend.push_back(dividend_level);
        volatility.push_back(volatility_level);
        maturity.push_back(maturity_level);
        is_call.push_back(call ? 1U : 0U);
    }

    [[nodiscard]] quantrisk::fast::OptionBatchView view() const {
        return quantrisk::fast::OptionBatchView{spot.data(),     strike.data(),     rate.data(),
                                                dividend.data(), volatility.data(), maturity.data(),
                                                is_call.data(),  spot.size()};
    }
};

Records synthetic_book(const std::size_t size, const quantrisk::Seed seed) {
    quantrisk::Rng rng(seed);
    Records records(size);
    for (std::size_t index = 0; index < size; ++index) {
        const Real spot = 80.0 + 40.0 * rng.uniform01();
        records.add(spot, spot * (0.8 + 0.4 * rng.uniform01()), 0.01 + 0.06 * rng.uniform01(), 0.0,
                    0.1 + 0.5 * rng.uniform01(), 0.05 + 2.0 * rng.uniform01(),
                    rng.uniform01() > 0.5);
    }
    return records;
}

template <typename T> bool bitwise_equal(const std::vector<T> &left, const std::vector<T> &right) {
    return left.size() == right.size() &&
           std::memcmp(left.data(), right.data(), left.size() * sizeof(T)) == 0;
}

} // namespace

TEST_CASE("batch prices agree with the scalar pricer record by record") {
    const Records records = synthetic_book(5000, 7);
    const std::vector<Real> batch = quantrisk::fast::price_batch_owned(records.view(), 4);
    REQUIRE(batch.size() == records.spot.size());
    for (std::size_t index = 0; index < batch.size(); ++index) {
        const MarketParams market{records.spot[index], records.rate[index], records.dividend[index],
                                  records.volatility[index], records.maturity[index]};
        const EuropeanOption option{records.is_call[index] != 0 ? OptionType::Call
                                                                : OptionType::Put,
                                    records.strike[index]};
        INFO("record " << index);
        REQUIRE(batch[index] == quantrisk::black_scholes(option, market).price);
    }
}

TEST_CASE("batch Greeks agree with the scalar pricer record by record") {
    const Records records = synthetic_book(2000, 11);
    const quantrisk::fast::GreeksBatch batch =
        quantrisk::fast::greeks_batch_owned(records.view(), 4);
    for (std::size_t index = 0; index < batch.size(); ++index) {
        const MarketParams market{records.spot[index], records.rate[index], records.dividend[index],
                                  records.volatility[index], records.maturity[index]};
        const EuropeanOption option{records.is_call[index] != 0 ? OptionType::Call
                                                                : OptionType::Put,
                                    records.strike[index]};
        const Greeks expected = quantrisk::black_scholes_greeks(option, market);
        INFO("record " << index);
        REQUIRE(batch.price[index] == quantrisk::black_scholes(option, market).price);
        REQUIRE(batch.delta[index] == expected.delta);
        REQUIRE(batch.gamma[index] == expected.gamma);
        REQUIRE(batch.vega[index] == expected.vega);
        REQUIRE(batch.theta[index] == expected.theta);
        REQUIRE(batch.rho[index] == expected.rho);
    }
}

TEST_CASE("the batch schedule is identical at one thread and at eight") {
    // Bitwise, not approximate: the claim is that the thread count cannot change the
    // arithmetic, and a tolerance would hide exactly the reordering this guards against.
    const Records records = synthetic_book(30000, 13);

    const quantrisk::fast::GreeksBatch single =
        quantrisk::fast::greeks_batch_owned(records.view(), 1);
    const quantrisk::fast::GreeksBatch multi =
        quantrisk::fast::greeks_batch_owned(records.view(), 8);

    REQUIRE(bitwise_equal(single.price, multi.price));
    REQUIRE(bitwise_equal(single.delta, multi.delta));
    REQUIRE(bitwise_equal(single.gamma, multi.gamma));
    REQUIRE(bitwise_equal(single.vega, multi.vega));
    REQUIRE(bitwise_equal(single.theta, multi.theta));
    REQUIRE(bitwise_equal(single.rho, multi.rho));
}

TEST_CASE("terminal simulation is identical at one thread and at eight") {
    const MarketParams market{100.0, 0.04, 0.01, 0.25, 1.5};
    const std::vector<Real> single =
        quantrisk::fast::simulate_terminal_owned(market, 300000, 99, 1);
    const std::vector<Real> multi = quantrisk::fast::simulate_terminal_owned(market, 300000, 99, 8);
    REQUIRE(single.size() == 300000);
    REQUIRE(bitwise_equal(single, multi));
}

TEST_CASE("the parallel Monte Carlo estimate is identical at one thread and at eight") {
    const MarketParams market{100.0, 0.03, 0.0, 0.2, 1.0};
    const EuropeanOption option{OptionType::Call, 105.0};
    const auto single = quantrisk::fast::price_european_parallel(option, market, 1000000, 5, 1);
    const auto multi = quantrisk::fast::price_european_parallel(option, market, 1000000, 5, 8);
    REQUIRE(single.price == multi.price);
    REQUIRE(single.standard_error == multi.standard_error);
    REQUIRE(single.blocks == multi.blocks);
}

TEST_CASE("the parallel Monte Carlo estimate is consistent with the analytic price") {
    const MarketParams market{100.0, 0.03, 0.0, 0.2, 1.0};
    const EuropeanOption option{OptionType::Call, 105.0};
    const Real analytic = quantrisk::black_scholes(option, market).price;
    const auto estimate = quantrisk::fast::price_european_parallel(option, market, 1000000, 21, 0);
    REQUIRE(estimate.standard_error > 0.0);
    REQUIRE(std::abs(estimate.price - analytic) < 4.0 * estimate.standard_error);
}

TEST_CASE("the Heston integral reduces to Black-Scholes as vol-of-vol vanishes") {
    quantrisk::fast::HestonAnalyticMarket market;
    market.spot = 100.0;
    market.rate = 0.03;
    market.dividend_yield = 0.01;
    market.initial_variance = 0.04;
    market.kappa = 2.0;
    market.theta = 0.04;
    // Small but above the closed-form cut-off, so the integral is actually exercised: the
    // residual against Black-Scholes is the O(xi) skew the model really has, not error.
    market.xi = 1e-3;
    market.rho = -0.5;
    market.maturity = 1.25;

    MarketParams parameters{100.0, 0.03, 0.01, 0.2, 1.25};
    for (const Real strike : {70.0, 90.0, 100.0, 110.0, 140.0}) {
        const Real analytic =
            quantrisk::black_scholes(EuropeanOption{OptionType::Call, strike}, parameters).price;
        INFO("strike " << strike);
        REQUIRE(quantrisk::fast::heston_call(market, strike) == Approx(analytic).margin(3e-3));
    }
}

TEST_CASE("Heston puts satisfy put-call parity") {
    quantrisk::fast::HestonAnalyticMarket market;
    market.spot = 100.0;
    market.rate = 0.04;
    market.dividend_yield = 0.015;
    market.initial_variance = 0.0324;
    market.kappa = 1.8;
    market.theta = 0.0529;
    market.xi = 0.62;
    market.rho = -0.72;
    market.maturity = 0.5;

    const Real discount_spot = market.spot * std::exp(-market.dividend_yield * market.maturity);
    for (const Real strike : {80.0, 95.0, 100.0, 105.0, 120.0}) {
        const Real call = quantrisk::fast::heston_call(market, strike);
        const Real put = quantrisk::fast::heston_put(market, strike);
        const Real discounted_strike = strike * std::exp(-market.rate * market.maturity);
        INFO("strike " << strike);
        REQUIRE(call - put == Approx(discount_spot - discounted_strike).margin(1e-10));
    }
}

TEST_CASE("the Heston integral agrees with the simulation inside its standard error") {
    quantrisk::fast::HestonAnalyticMarket analytic_market;
    analytic_market.spot = 100.0;
    analytic_market.rate = 0.03;
    analytic_market.dividend_yield = 0.0;
    analytic_market.initial_variance = 0.04;
    analytic_market.kappa = 2.0;
    analytic_market.theta = 0.04;
    analytic_market.xi = 0.3;
    analytic_market.rho = -0.5;
    analytic_market.maturity = 1.0;

    quantrisk::HestonParams simulation_market;
    simulation_market.spot = analytic_market.spot;
    simulation_market.rate = analytic_market.rate;
    simulation_market.dividend_yield = analytic_market.dividend_yield;
    simulation_market.initial_variance = analytic_market.initial_variance;
    simulation_market.kappa = analytic_market.kappa;
    simulation_market.theta = analytic_market.theta;
    simulation_market.xi = analytic_market.xi;
    simulation_market.rho = analytic_market.rho;
    simulation_market.maturity = analytic_market.maturity;

    quantrisk::Rng rng(4242);
    const auto simulated = quantrisk::price_heston_european(
        simulation_market, EuropeanOption{OptionType::Call, 100.0}, 400000, 400, rng);
    const Real analytic = quantrisk::fast::heston_call(analytic_market, 100.0);

    INFO("analytic " << analytic << " simulated " << simulated.price << " se "
                     << simulated.standard_error);
    // Four standard errors plus the discretisation gap a 400-step full-truncation scheme
    // can leave at this vol-of-vol; the point is agreement, not equality.
    REQUIRE(std::abs(analytic - simulated.price) <
            4.0 * simulated.standard_error + 0.01 * analytic);
}

TEST_CASE("implied volatility round-trips a Black-Scholes price") {
    const Real spot = 100.0;
    const Real strike = 105.0;
    const Real rate = 0.03;
    const Real dividend = 0.01;
    const Real maturity = 0.75;
    const Real volatility = 0.23;
    const MarketParams market{spot, rate, dividend, volatility, maturity};

    for (const OptionType type : {OptionType::Call, OptionType::Put}) {
        const Real price = quantrisk::black_scholes(EuropeanOption{type, strike}, market).price;
        const Real recovered = quantrisk::fast::implied_volatility(
            price, spot, strike, rate, dividend, maturity, type == OptionType::Call);
        INFO("type " << quantrisk::to_string(type));
        REQUIRE(recovered == Approx(volatility).epsilon(1e-10));
    }
}

TEST_CASE("implied volatility refuses a quote below intrinsic value") {
    const Real value = quantrisk::fast::implied_volatility(0.01, 100.0, 50.0, 0.0, 0.0, 1.0, true);
    REQUIRE(std::isnan(value));
}

TEST_CASE("Greek aggregation weights each leg by its quantity") {
    const Records records = synthetic_book(4, 3);
    const quantrisk::fast::GreeksBatch batch =
        quantrisk::fast::greeks_batch_owned(records.view(), 1);
    const std::vector<Real> quantity{2.0, -1.0, 3.0, -4.0};
    const auto total = quantrisk::fast::aggregate_greeks(batch, quantity, records.spot);

    Real expected_delta = 0.0;
    Real expected_value = 0.0;
    for (std::size_t index = 0; index < quantity.size(); ++index) {
        expected_delta += quantity[index] * batch.delta[index];
        expected_value += quantity[index] * batch.price[index];
    }
    REQUIRE(total.delta == Approx(expected_delta).epsilon(1e-14));
    REQUIRE(total.value == Approx(expected_value).epsilon(1e-14));
}
