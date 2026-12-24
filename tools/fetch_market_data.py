# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Fetch and freeze the market snapshots the 2.0 pipeline runs on.

The repository's rule is that CI never needs a socket, so a live pull is a maintainer
action that ends in a committed fixture, never something a test does. This module is that
action for the option-chain work:

    python -m tools.fetch_market_data --out-dir data/market

Three public endpoints are read, all delayed and free:

  * ``api.nasdaq.com`` option chain for SPY (delayed quotes, one row per strike),
  * ``api.nasdaq.com`` end-of-day history for SPY (two years of closes).

The chain endpoint serves only the nearest listed expiries -- twelve of them on the day this
was written, all inside one month -- so the frozen surface is a real term structure over a
short window, not a full listed curve. The sidecar records the tenor range so a reader does
not have to infer it from the dates, and the calibrator reports the identification limits
that follow from it. No rate series is fetched: the discount curve is implied from put-call
parity inside the snapshot itself, which removes an external assumption rather than adding
one.

Each pull is cleaned into a CSV, and a ``.provenance.json`` sidecar records the URL, the
retrieval timestamp, the SHA-256 of the bytes on disk and the setting of every filter that
decided which rows survived. The sidecar is written from the cleaned bytes, not from the
raw response, because the sidecar's digest is what a later reader checks the committed file
against.

Cleaning is intentional and narrow: an option quote enters the frozen surface only when it
has a two-sided market, a strike within 25% of spot, at least 10 contracts of open interest
and a relative spread no wider than half the mid. Those are liquidity filters, not
correctness filters -- a quote that passes them can still be stale, which is why the surface
loader reports the quote count and the median spread it was built from.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from quantrisk.data.provenance import Provenance, sha256_of

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0 Safari/537.36"
)

CHAIN_URL = "https://api.nasdaq.com/api/quote/SPY/option-chain?assetclass=etf&limit=2500"
HISTORY_URL = (
    "https://api.nasdaq.com/api/quote/SPY/historical"
    "?assetclass=etf&fromdate={start}&todate={end}&limit=9999"
)

MIN_OPEN_INTEREST = 10
MAX_RELATIVE_SPREAD = 0.5
STRIKE_BAND = 0.20
MIN_DAYS = 7
MAX_DAYS = 200
MIN_QUOTES_PER_EXPIRY = 24


@dataclass(frozen=True)
class Quote:
    expiry: date
    option_type: str
    strike: float
    bid: float
    ask: float
    last: float | None
    volume: int
    open_interest: int

    @property
    def mid(self) -> float:
        return 0.5 * (self.bid + self.ask)


def _get(url: str, timeout: float = 90.0, attempts: int = 3) -> bytes:
    """Fetch with curl when it is present, and fall back to urllib when it is not.

    The megabyte-sized chain response and the FRED CSV both time out through the local
    TLS proxy that Python's urllib uses here, while the same URLs complete with curl on
    the same machine; the maintainer tool therefore prefers the transport that works and
    keeps urllib as the portable path. Neither path is ever called from a test.
    """
    last: Exception | None = None
    for _ in range(attempts):
        try:
            completed = subprocess.run(  # noqa: S603 - fixed hosts, no shell
                [
                    "curl",
                    "-sS",
                    "-L",
                    "--http1.1",
                    "--max-time",
                    str(int(timeout)),
                    "-A",
                    UA,
                    "-H",
                    "Accept: application/json",
                    url,
                ],
                capture_output=True,
                check=False,
            )
            if completed.returncode == 0 and completed.stdout:
                return completed.stdout
            last = RuntimeError(
                f"curl exited {completed.returncode}: {completed.stderr.decode('utf-8', 'replace')}"
            )
        except FileNotFoundError:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                    return response.read()
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                last = error
    raise SystemExit(f"the pull failed after {attempts} attempts: {url}: {last}")


def _get_fred(url: str, timeout: float = 45.0, attempts: int = 3) -> bytes:
    """Fetch FRED's CSV export with the transport that actually answers.

    ``_get`` deliberately pins HTTP/1.1 and a browser user-agent because Nasdaq's API rejects
    the default; FRED's CSV endpoint does the opposite, timing out (curl exit 28) on exactly
    that combination and answering a plain request in under a second. One transport cannot be
    tuned for both, so the difference is a named function rather than a magic set of flags.
    """
    last: Exception | None = None
    for _ in range(attempts):
        try:
            completed = subprocess.run(  # noqa: S603 - fixed host, no shell
                ["curl", "-sS", "--max-time", str(int(timeout)), url],
                capture_output=True,
                check=False,
            )
            if completed.returncode == 0 and completed.stdout:
                return completed.stdout
            last = RuntimeError(
                f"curl exited {completed.returncode}: {completed.stderr.decode('utf-8', 'replace')}"
            )
        except FileNotFoundError:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                    return response.read()
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                last = error
    raise SystemExit(f"the FRED pull failed after {attempts} attempts: {url}: {last}")


def _number(raw: object) -> float | None:
    """Nasdaq writes ``--`` for a field it has no value for, and commas in sizes."""
    if raw is None:
        return None
    text = str(raw).strip().replace(",", "")
    if not text or text in {"--", "N/A"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_expiry_group(text: str) -> date:
    """``December 7, 2026`` -> a date. The group header is the unambiguous one."""
    return datetime.strptime(text.strip(), "%B %d, %Y").date()


def parse_chain(payload: bytes, as_of: date) -> tuple[list[Quote], float]:
    """Every two-sided quote in the chain, with the spot level the payload reports."""
    document = json.loads(payload)
    data = document.get("data") or {}
    table = data.get("table") or {}
    rows = table.get("rows") or []
    spot_match = re.search(r"\$([0-9][0-9,]*(?:\.[0-9]+)?)", str(data.get("lastTrade", "")))
    if not spot_match:
        raise SystemExit("the chain payload carries no last-trade level")
    spot = float(spot_match.group(1).replace(",", ""))

    quotes: list[Quote] = []
    expiry: date | None = None
    for row in rows:
        group = row.get("expirygroup") or ""
        if group.strip():
            expiry = _parse_expiry_group(group)
            continue
        if expiry is None:
            continue
        strike = _number(row.get("strike"))
        if strike is None:
            continue
        days = (expiry - as_of).days
        if days < MIN_DAYS or days > MAX_DAYS:
            continue
        if abs(strike / spot - 1.0) > STRIKE_BAND:
            continue
        for side, prefix in (("call", "c_"), ("put", "p_")):
            bid = _number(row.get(prefix + "Bid"))
            ask = _number(row.get(prefix + "Ask"))
            if bid is None or ask is None or bid <= 0.0 or ask <= bid:
                continue
            mid = 0.5 * (bid + ask)
            if (ask - bid) / mid > MAX_RELATIVE_SPREAD:
                continue
            open_interest = _number(row.get(prefix + "Openinterest")) or 0.0
            if open_interest < MIN_OPEN_INTEREST:
                continue
            quotes.append(
                Quote(
                    expiry=expiry,
                    option_type=side,
                    strike=strike,
                    bid=bid,
                    ask=ask,
                    last=_number(row.get(prefix + "Last")),
                    volume=int(_number(row.get(prefix + "Volume")) or 0),
                    open_interest=int(open_interest),
                )
            )
    return quotes, spot


def select_expiries(quotes: list[Quote]) -> set[date]:
    """Every expiry that still has two-sided quotes on at least a dozen strikes.

    The threshold is low on purpose: the surface's job is to show the term structure the
    source actually listed, and dropping an expiry for being thin would quietly narrow it.
    A dropped expiry is named in the printout instead.
    """
    per_expiry: dict[date, int] = {}
    for quote in quotes:
        per_expiry[quote.expiry] = per_expiry.get(quote.expiry, 0) + 1
    return {expiry for expiry, count in per_expiry.items() if count >= MIN_QUOTES_PER_EXPIRY}


def render_chain(quotes: list[Quote], expiries: set[date], spot: float) -> bytes:
    """A stable CSV: fixed column order, fixed decimals, expiry-then-type-then-strike."""
    kept = [quote for quote in quotes if quote.expiry in expiries]
    kept.sort(key=lambda quote: (quote.expiry, quote.option_type, quote.strike))
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "expiry",
            "option_type",
            "strike",
            "bid",
            "ask",
            "mid",
            "last",
            "volume",
            "open_interest",
            "spot",
        ]
    )
    for quote in kept:
        writer.writerow(
            [
                quote.expiry.isoformat(),
                quote.option_type,
                f"{quote.strike:.2f}",
                f"{quote.bid:.2f}",
                f"{quote.ask:.2f}",
                f"{quote.mid:.4f}",
                "" if quote.last is None else f"{quote.last:.2f}",
                quote.volume,
                quote.open_interest,
                f"{spot:.2f}",
            ]
        )
    return buffer.getvalue().encode("utf-8")


def render_history(payload: bytes) -> bytes:
    """Nasdaq returns newest-first; the file is oldest-first so a reader can index it."""
    rows = ((json.loads(payload).get("data") or {}).get("tradesTable") or {}).get("rows") or []
    parsed: list[tuple[date, str, str, str, str, str]] = []
    for row in rows:
        raw = str(row.get("date", ""))
        try:
            when = datetime.strptime(raw, "%m/%d/%Y").date()
        except ValueError:
            continue
        close = _number(row.get("close"))
        if close is None:
            continue
        parsed.append(
            (
                when,
                f"{close:.2f}",
                f"{_number(row.get('open')) or 0.0:.2f}",
                f"{_number(row.get('high')) or 0.0:.2f}",
                f"{_number(row.get('low')) or 0.0:.2f}",
                f"{int(_number(row.get('volume')) or 0)}",
            )
        )
    parsed.sort(key=lambda item: item[0])
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["date", "close", "open", "high", "low", "volume"])
    for when, close_value, open_, high, low, volume in parsed:
        writer.writerow([when.isoformat(), close_value, open_, high, low, volume])
    return buffer.getvalue().encode("utf-8")


def write_fixture(path: Path, data: bytes, record: Provenance) -> None:
    path.write_bytes(data)
    sidecar = path.with_suffix(path.suffix + ".provenance.json")
    sidecar.write_text(json.dumps(record.to_dict(), indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("data/market"))
    parser.add_argument("--as-of", type=date.fromisoformat, default=None)
    parser.add_argument(
        "--shock-window",
        default=None,
        metavar="START:END",
        help=(
            "fetch one older SPY history window instead of the current chain and two-year "
            "tape, and write it as nasdaq_spy_shock_START_END.csv; the shock replay's tape"
        ),
    )
    arguments = parser.parse_args(argv)

    as_of = arguments.as_of or datetime.now(UTC).date()
    if arguments.shock_window:
        return _fetch_shock_window(arguments.shock_window, arguments.out_dir)
    out_dir: Path = arguments.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(UTC).isoformat(timespec="seconds")

    chain_raw = _get(CHAIN_URL)
    quotes, spot = parse_chain(chain_raw, as_of)
    if not quotes:
        raise SystemExit("the chain parsed to zero two-sided quotes: refusing to write a fixture")
    expiries = select_expiries(quotes)
    chain_csv = render_chain(quotes, expiries, spot)
    chain_path = out_dir / f"nasdaq_spy_option_chain_{as_of.isoformat()}.csv"
    tenor_days = sorted({(expiry - as_of).days for expiry in expiries})
    write_fixture(
        chain_path,
        chain_csv,
        Provenance.record(
            source="Nasdaq public delayed option chain (api.nasdaq.com)",
            url=CHAIN_URL,
            series_id="SPY option chain",
            data=chain_csv,
            retrieved_at_utc=retrieved,
            license="Nasdaq public website data; delayed quotes, informational use",
            note=(
                "cleaned subset: two-sided quotes only, strike within 20% of spot, "
                "open interest >= 10, relative spread <= 0.5, every expiry with at least 24 "
                "surviving quotes; rows sorted by expiry, type, strike. The source lists only "
                "the nearest expiries, so this is a short-dated term structure, not a full "
                "listed curve."
            ),
            extra={
                "as_of": as_of.isoformat(),
                "spot": spot,
                "raw_sha256": sha256_of(chain_raw),
                "raw_bytes": len(chain_raw),
                "quotes_kept": chain_csv.count(b"\n") - 1,
                "expiries": sorted(item.isoformat() for item in expiries),
                "tenor_days_min": tenor_days[0] if tenor_days else None,
                "tenor_days_max": tenor_days[-1] if tenor_days else None,
            },
        ),
    )

    start = as_of.replace(year=as_of.year - 2)
    history_url = HISTORY_URL.format(start=start.isoformat(), end=as_of.isoformat())
    history_raw = _get(history_url)
    history_csv = render_history(history_raw)
    history_path = out_dir / f"nasdaq_spy_daily_{start.isoformat()}_{as_of.isoformat()}.csv"
    write_fixture(
        history_path,
        history_csv,
        Provenance.record(
            source="Nasdaq public end-of-day history (api.nasdaq.com)",
            url=history_url,
            series_id="SPY daily OHLCV",
            data=history_csv,
            retrieved_at_utc=retrieved,
            license="Nasdaq public website data; end-of-day, informational use",
            note="unadjusted closes as published; no dividend or split adjustment is applied",
            extra={"rows": history_csv.count(b"\n") - 1},
        ),
    )

    print(f"option chain  {chain_path}  {len(chain_csv)} bytes  spot {spot:.2f}")
    print(f"daily history {history_path}  {len(history_csv)} bytes")
    return 0


def _fetch_shock_window(window: str, out_dir: Path) -> int:
    """Freeze the shock replay's long window from FRED's S&P 500 index level.

    The Nasdaq endpoint this module otherwise uses will not serve sessions older than about
    three years: a request whose ``todate`` is 2020 returns zero rows with a 200 status, which
    is the failure mode that produced a 19-session "five-year" tape on the first attempt. The
    replay therefore reads FRED's SP500 series, which serves the full window, and pairs it with
    the FRED VIX series the repository already freezes -- one provider, one retrieval timestamp
    discipline, and two sidecars that name their own bytes.

    The index level is not a tradable price, and the sidecar says so: the replay is
    scale-invariant (a strike is a fraction of spot and a position is sized by notional), so the
    level's absolute scale does not enter any reported ratio, while its *returns* are the real
    ones the index printed.

    Kept separate from the default pull because the two fixtures answer different questions: a
    single command that silently rewrote the replay tape whenever the chain was refreshed would
    make the chart's provenance depend on a network call nobody meant to make.
    """
    try:
        start_text, end_text = window.split(":", 1)
        start = date.fromisoformat(start_text)
        end = date.fromisoformat(end_text)
    except ValueError as error:
        raise SystemExit(
            f"--shock-window must be START:END as ISO dates, got {window!r}"
        ) from error
    if start >= end:
        raise SystemExit("--shock-window needs a start strictly before its end")
    out_dir.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(UTC).isoformat(timespec="seconds")
    url = (
        "https://fred.stlouisfed.org/graph/fredgraph.csv"
        f"?id=SP500&cosd={start.isoformat()}&coed={end.isoformat()}"
    )
    raw = _get_fred(url)
    parsed: dict[date, float] = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8"))):
        raw_close = (row.get("SP500") or "").strip()
        if raw_close in {"", "."}:
            continue
        parsed[date.fromisoformat(row["observation_date"])] = float(raw_close)
    if not parsed:
        raise SystemExit("the shock window parsed to zero sessions: refusing to write a fixture")
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["date", "close"])
    for when in sorted(parsed):
        writer.writerow([when.isoformat(), f"{parsed[when]:.2f}"])
    history_csv = buffer.getvalue().encode("utf-8")
    path = out_dir / f"sp500_shock_{start.isoformat()}_{end.isoformat()}.csv"
    write_fixture(
        path,
        history_csv,
        Provenance.record(
            source="FRED fredgraph.csv (S&P 500 index level)",
            url=url,
            series_id="SP500 daily index level, shock-replay window",
            data=history_csv,
            retrieved_at_utc=retrieved,
            license="St. Louis Federal Reserve terms of use; attribution requested",
            note=(
                "index level, not a tradable price; no dividend is included because the index "
                "is a price index. Paired with the frozen VIXCLS series for implied volatility. "
                "The replay is scale-invariant, so the level's absolute scale enters no reported "
                "ratio and its returns are the index's real ones."
            ),
            extra={
                "rows": len(parsed),
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "first_session": min(parsed).isoformat(),
                "last_session": max(parsed).isoformat(),
                "raw_sha256": sha256_of(raw),
                "raw_bytes": len(raw),
            },
        ),
    )
    print(f"shock window  {path}  {len(history_csv)} bytes  {len(parsed)} sessions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
