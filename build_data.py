"""Screen the S&P 500 and write results.json for the app."""
import io, json, math, time, urllib.request
import pandas as pd, yfinance as yf
from stock_screener import screen, row

def sp500():
    req = urllib.request.Request("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
                                 headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req).read().decode()
    return [s.replace(".", "-") for s in pd.read_html(io.StringIO(html))[0]["Symbol"]]

def scores(t):
    inc, bs, cf = t.income_stmt, t.balance_sheet, t.cashflow
    def two(df, name):
        s = row(df, name)
        return (float(s.iloc[0]), float(s.iloc[1])) if len(s) > 1 else (math.nan, math.nan)
    rev, gp, ni = two(inc, "Total Revenue"), two(inc, "Gross Profit"), two(inc, "Net Income")
    ebit, sga = two(inc, "EBIT"), two(inc, "Selling General And Administration")
    ta, ca, cl = two(bs, "Total Assets"), two(bs, "Current Assets"), two(bs, "Current Liabilities")
    ltd, eq, re = two(bs, "Long Term Debt"), two(bs, "Stockholders Equity"), two(bs, "Retained Earnings")
    ar, ppe, sh = two(bs, "Accounts Receivable"), two(bs, "Net PPE"), two(bs, "Ordinary Shares Number")
    cfo, dep = two(cf, "Operating Cash Flow"), two(cf, "Depreciation And Amortization")
    out = {}
    def attempt(key, fn):
        try:
            v = fn()
            if math.isfinite(v):
                out[key] = round(v, 2)
        except ZeroDivisionError:
            pass
    attempt("z_score", lambda: 6.56*(ca[0]-cl[0])/ta[0] + 3.26*re[0]/ta[0] + 6.72*ebit[0]/ta[0] + 1.05*eq[0]/(ta[0]-eq[0]))
    attempt("accruals_pct", lambda: (ni[0]-cfo[0])/ta[0]*100)
    def f_score():
        g = lambda y: gp[y]/rev[y]
        pairs = [(ni[0],0), (cfo[0],0), (ni[0]/ta[0],ni[1]/ta[1]), (cfo[0],ni[0]), (ltd[1]/ta[1],ltd[0]/ta[0]),
                 (ca[0]/cl[0],ca[1]/cl[1]), (sh[1],sh[0]), (g(0),g(1)), (rev[0]/ta[0],rev[1]/ta[1])]
        if any(math.isnan(v) for p in pairs for v in p):
            return math.nan
        return sum((a >= b) if i == 6 else (a > b) for i, (a, b) in enumerate(pairs))
    attempt("f_score", f_score)
    def m_score():
        gm = lambda y: gp[y]/rev[y]
        soft = lambda y: 1-(ca[y]+ppe[y])/ta[y]
        dr = lambda y: dep[y]/(dep[y]+ppe[y])
        lev = lambda y: (cl[y]+ltd[y])/ta[y]
        return (-4.84 + .92*(ar[0]/rev[0])/(ar[1]/rev[1]) + .528*gm(1)/gm(0) + .404*soft(0)/soft(1)
                + .892*rev[0]/rev[1] + .115*dr(1)/dr(0) - .172*(sga[0]/rev[0])/(sga[1]/rev[1])
                + 4.679*(ni[0]-cfo[0])/ta[0] - .327*lev(0)/lev(1))
    attempt("m_score", m_score)
    return out

def returns(t):
    close = t.history(period="1y", auto_adjust=True)["Close"].dropna()
    out = {}
    for key, months in (("r3", 3), ("r6", 6), ("r12", 12)):
        start = close.index[-1] - pd.DateOffset(months=months)
        past = close[close.index <= start]
        if key == "r12":
            past = close.iloc[:1] if len(close) > 240 else past
        if len(past):
            out[key] = round((close.iloc[-1]/past.iloc[-1]-1)*100, 1)
    return out

def main():
    results = []
    tickers = sp500()
    for n, tk in enumerate(tickers, 1):
        print(n, tk, flush=True)
        try:
            t = yf.Ticker(tk)
            d = screen(tk, t)
            i = t.info
            d.update(name=i.get("shortName", tk), beta=i.get("beta"),
                     dividend=bool(i.get("dividendRate")), **returns(t))
            if d["type"] == "company":
                d.update(scores(t))
            results.append(d)
        except Exception as e:
            print("  skipped:", e)
        time.sleep(1.5)
    if len(results) < len(tickers) * 0.8:
        raise SystemExit("Too many failures; keeping the old results.")
    with open("results.json", "w") as f:
        json.dump({"updated": time.strftime("%d %B %Y"), "stocks": results}, f, default=float)

if __name__ == "__main__":
    main()
