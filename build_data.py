"""Screen the S&P 500 and write results.json for the app."""
import io, json, math, os, time, urllib.request
import pandas as pd, yfinance as yf
from stock_screener import screen, row

WIKI = "https://en.wikipedia.org/wiki/"
NIKKEI = "https://indexes.nikkei.co.jp/en/nkave/index/component"
INDICES = {  # region: {menu name: (page, suffix Yahoo needs)}
    "USA": {"S&P 500 (large US)": (WIKI + "List_of_S%26P_500_companies", ""),
            "S&P 400 (mid US)": (WIKI + "List_of_S%26P_400_companies", ""),
            "S&P 600 (small US)": (WIKI + "List_of_S%26P_600_companies", ""),
            "Nasdaq-100": (WIKI + "Nasdaq-100", "")},
    "Europe": {"FTSE 100 (UK)": (WIKI + "FTSE_100_Index", ".L"),
               "FTSE 250 (UK)": (WIKI + "FTSE_250_Index", ".L"),
               "DAX (Germany)": (WIKI + "DAX", ".DE"),
               "AEX (Netherlands)": (WIKI + "AEX_index", ".AS")},
    "Asia": {"Nikkei 225 (Japan)": (NIKKEI, ".T"),
             "KOSPI 200 (South Korea)": (WIKI + "KOSPI_200", ".KS")},
}
DAY = {"Saturday": "USA", "Sunday": "Europe", "Monday": "Asia"}
REGION = os.environ.get("REGION") or DAY.get(time.strftime("%A"), "USA")

def symbol(x, suffix):
    x = str(x).strip().upper()
    if suffix == ".KS":
        x = x.split(".")[0].zfill(6)
    if suffix and x.endswith(suffix):
        return x
    return x.rstrip(".").replace(".", "-") + suffix

def members(url, suffix):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req).read().decode()
    found = []
    for table in pd.read_html(io.StringIO(html), converters={"Symbol": str, "Code": str}):
        for col in ("Symbol", "Ticker", "Code", "Ticker symbol"):
            if col in table.columns:
                part = [symbol(x, suffix) for x in table[col].dropna()]
                if url == NIKKEI:          # one table per industry
                    found += part
                elif len(part) >= 20:
                    return part
    if len(found) < 200:
        raise ValueError("no complete ticker table")
    return found

def all_tickers():
    found = {}
    for name, (url, suffix) in INDICES[REGION].items():
        try:
            part = members(url, suffix)
            print(name, len(part))
            for tk in part:
                found.setdefault(tk, []).append(name)
        except Exception as e:
            print("Could not read", name, e)
    if os.path.exists("tickers.txt"):
        with open("tickers.txt") as f:
            for tk in f.read().upper().replace(",", " ").split():
                found.setdefault(tk, []).append("My list")
    return found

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
    tickers = all_tickers()
    for n, tk in enumerate(tickers, 1):
        print(n, tk, flush=True)
        try:
            t = yf.Ticker(tk)
            d = screen(tk, t)
            i = t.info
            d.update(indices=tickers[tk], name=i.get("shortName", tk), beta=i.get("beta"),
                     dividend=bool(i.get("dividendRate")), **returns(t))
            if d["type"] == "company":
                d.update(scores(t))
            results.append(d)
        except Exception as e:
            print("  skipped:", e)
        time.sleep(1)
    if not results or len(results) < len(tickers) * 0.8:
        raise SystemExit("Too many failures; keeping the old results.")
    # keep the other regions' earlier results
    if os.path.exists("results.json"):
        with open("results.json") as f:
            old = json.load(f)["stocks"]
        mine = set(INDICES[REGION])
        done = {r["ticker"] for r in results}
        results += [r for r in old if r["ticker"] not in done and not mine & set(r.get("indices", []))]
    with open("results.json", "w") as f:
        json.dump({"updated": time.strftime("%d %B %Y"), "stocks": results}, f, default=float)

if __name__ == "__main__":
    main()
