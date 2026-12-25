"""Live prices for what Yahoo only has late.

The exchanges sell their real-time futures prices, so every free futures quote (Yahoo's, CNBC's, TradingView's)
is ten minutes old, and Yahoo's dollar index with them. Two ways round that:

Futures: OANDA quotes the same six markets live (over Finnhub's free stream). Its price runs a nearly constant gap
away from the future's, so the future now is OANDA's price now plus that gap. The gap is measured, not assumed: each
late price Yahoo hands out is set against what OANDA quoted at the second it traded. The same comparison says how
far off the estimate was (`errors`).

VIX, the 10-year yield and the dollar index: CNBC has the real ones, marked real time, for the asking."""
from collections import deque
import datetime
import statistics
import threading
import time
import urllib.parse

# future -> (OANDA's name at Finnhub, the step its price moves in)
LEADS = {'ES=F': ('OANDA:SPX500_USD', .25), 'NQ=F': ('OANDA:NAS100_USD', .25), 'YM=F': ('OANDA:US30_USD', 1),
         'RTY=F': ('OANDA:US2000_USD', .1), 'GC=F': ('OANDA:XAU_USD', .1), 'CL=F': ('OANDA:WTICO_USD', .01)}
FUTURES = {lead: future for future, (lead, _) in LEADS.items()}
CNBC = {'^VIX': '.VIX', '^TNX': 'US10Y', 'DX-Y.NYB': '.DXY'}
CNBC_URL = ('https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?requestMethod=itv&noform=1'
            '&partnerId=2&fund=1&exthrs=1&output=json&symbols=')
KEEP = 25*60        # seconds of OANDA prices kept: must reach back past the exchange's ten minutes
QUIET = 90          # no OANDA price for any market in this long: the stream is down or everything is shut
MATCH = 300         # OANDA quotes only changes, so its last price stands; one this much older than the late trade does not count
GAP_PRINTS = 12     # late prices the gap is the middle value of
GAP_LASTS = 4*86400  # a gap kept from an earlier run is good this long (over a weekend)
LATE = 120, 1200    # a quote this old is late; one older still has simply stopped trading
CNBC_LASTS = 60     # seconds a CNBC answer counts after it was fetched


class Live:
    """What is known about the markets above. `path` keeps the gaps, so a restart does not wait ten minutes."""

    def __init__(self, load=lambda: {}, save=lambda gaps: None):
        self.lock, self.save, self.saved_at = threading.Lock(), save, 0
        self.leads = {future: deque() for future in LEADS}     # (time, OANDA's price)
        self.gaps = {future: deque(maxlen=GAP_PRINTS) for future in LEADS}
        self.errors = {future: deque(maxlen=60) for future in LEADS}  # estimate minus the real price, once known
        self.real = {}      # symbol -> (price, time it traded): the late quotes
        self.heard = 0      # when OANDA last quoted anything
        self.quotes = {}    # CNBC's: symbol -> dict(price, start, at, fetched)
        self.held = {}      # gaps from an earlier run
        now = time.time()
        for future, kept in (load() or {}).items():
            if future in LEADS and now-kept['at'] < GAP_LASTS:
                self.held[future] = float(kept['gap'])

    def gap(self, future):
        found = self.gaps[future]
        return statistics.median(found) if len(found) >= 3 else self.held.get(future)

    def lead(self, name, price, at, now=None):
        """One OANDA price. Returns the future it moves and the estimate, or None before the gap is known."""
        future = FUTURES[name]
        with self.lock:
            prices = self.leads[future]
            prices.append((at, price))
            while prices[0][0] < at-KEEP:
                prices.popleft()
            self.heard = time.time() if now is None else now
        quote = self.quote(future, now)
        return (future, quote['price']) if quote else None

    def learn(self, future, price, at):
        """One late but real price of a future, and when it traded: check the estimate by it, then the gap."""
        with self.lock:
            if self.real.get(future, (0, 0))[1] >= at:
                return
            self.real[future] = (price, at)
            then = next((lead for lead in reversed(self.leads.get(future, ())) if lead[0] <= at), None)
            if not then or at-then[0] > MATCH:
                return
            known = self.gap(future)
            if known is not None:
                self.errors[future].append(then[1]+known-price)
            self.gaps[future].append(price-then[1])
            keep = time.time()-self.saved_at > 60 and {name: dict(gap=self.gap(name), at=time.time()) for name in LEADS if self.gap(name) is not None}
            if keep:
                self.saved_at = time.time()
        if keep:
            self.save(keep)

    def quote(self, symbol, now=None):
        """The live price of a symbol: dict(price, at, source, start: the close its day is measured from, if the
        source says). None when there is nothing live, and the late price is all there is."""
        now = time.time() if now is None else now
        with self.lock:
            if symbol in LEADS:
                gap, prices = self.gap(symbol), self.leads[symbol]
                if gap is None or not prices or now-self.heard > QUIET or now-prices[-1][0] > LATE[1]:
                    return None
                at, price = prices[-1]
                step = LEADS[symbol][1]
                return dict(price=round(round((price+gap)/step)*step, 4), at=at, source='oanda', start=None)
            found = self.quotes.get(symbol)
            return found if found and now-found['fetched'] < CNBC_LASTS else None

    def late(self, symbol, now=None):
        """Whether all there is for this symbol is a price from minutes ago while its market trades on."""
        now = time.time() if now is None else now
        if symbol not in self.real or self.quote(symbol, now):
            return False
        return LATE[0] < now-self.real[symbol][1] < LATE[1]

    def report(self):
        """Where each price comes from, how old it is, and how far off the futures have been."""
        now, out = time.time(), {}
        for symbol in [*LEADS, *CNBC]:
            quote, real = self.quote(symbol, now), self.real.get(symbol)
            errors = [abs(error) for error in self.errors.get(symbol, ())]
            out[symbol] = dict(source=quote['source'] if quote else 'yahoo', price=quote['price'] if quote else real and real[0],
                               age=round(now-(quote['at'] if quote else real[1]), 1) if quote or real else None,
                               yahoo_age=round(now-real[1], 1) if real else None, late=self.late(symbol, now))
            if errors:
                out[symbol].update(checks=len(errors), typical_error=round(statistics.median(errors), 4), worst_error=round(max(errors), 4))
        return out

    def poll(self, fetch, stocks):
        """Ask CNBC once. Returns [(symbol, price)] for the three, and [(stock, price, time)] for the trades
        outside the regular session of the stocks named."""
        names = {theirs: ours for ours, theirs in CNBC.items()}
        names.update({stock.replace('-', '.'): stock for stock in stocks})
        rows = fetch(CNBC_URL+urllib.parse.quote('|'.join(names)))['FormattedQuoteResult']['FormattedQuote']
        moved, extended = [], []
        for row in rows:
            symbol = names.get(row.get('symbol'))
            try:
                if symbol in CNBC:
                    if row.get('realTime') != 'true':
                        continue  # late as well: no better than Yahoo's
                    quote = dict(price=number(row['last']), start=number(row['previous_day_closing']), at=moment(row['last_time']),
                                 fetched=time.time(), source='cnbc')
                    with self.lock:
                        self.quotes[symbol] = quote
                    moved.append((symbol, quote['price']))
                elif symbol and row.get('ExtendedMktQuote'):
                    more = row['ExtendedMktQuote']
                    extended.append((symbol, number(more['last']), moment(more['last_time'])))
            except (KeyError, ValueError, TypeError, AttributeError):
                pass  # a row without a price
        return moved, extended


def number(text):
    return float(text.replace(',', '').rstrip('%'))


def moment(text):
    """CNBC's time as seconds. A bare date (a finished day) has no time of day and is refused."""
    if 'T' not in text:
        raise ValueError(text)
    return datetime.datetime.fromisoformat(text).timestamp()
