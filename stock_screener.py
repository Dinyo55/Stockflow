"""Screen stocks with free Yahoo Finance data (unofficial; check figures against company filings).
Setup:  pip install yfinance pandas
Run:    python stock_screener.py                 (sample list)
        python stock_screener.py tickers.txt     (one ticker per line; UK ends .L, Canada .TO)
"""
import sys, time
import yfinance as yf
import pandas as pd

SAMPLE = ["AAPL","MSFT","KO","JNJ","TXN","CMA","JPM","BARC.L","LLOY.L","ULVR.L","TSCO.L","RY.TO","TD.TO","CNR.TO"]
DISCOUNT, TERMINAL, SAFETY = 0.10, 0.025, 25   # safety margin in %
MIN_PASS = 4                                   # quality tests passed, out of 6

def row(df, name):
    if df is None or name not in df.index:
        return pd.Series(dtype=float)
    return df.loc[name].dropna()               # newest year first

def first(s):
    return float(s.iloc[0]) if len(s) else None

def ratio(a, b):
    return a / b if a is not None and b is not None and b > 0 else None

def value_per_share(cash, growth):
    total, f = 0.0, cash
    for year in range(1, 11):
        f *= 1 + growth
        total += f / (1 + DISCOUNT) ** year
    return total + f * (1 + TERMINAL) / (DISCOUNT - TERMINAL) / (1 + DISCOUNT) ** 10

def screen(ticker, t=None):
    t = t or yf.Ticker(ticker)
    i, inc, bs, cf = t.info, t.income_stmt, t.balance_sheet, t.cashflow
    price = i.get("currentPrice")
    currency = i.get("currency")
    if not price:
        raise ValueError("no price")
    if currency == "GBp":                      # London prices are in pence
        price, currency = price / 100, "GBP"
    out = {"ticker": ticker, "price": round(price, 2), "currency": currency}
    roe = i.get("returnOnEquity")

    if "Bank" in (i.get("industry") or ""):
        tbv = first(row(bs, "Tangible Book Value"))
        rote = ratio(first(row(inc, "Net Income")), tbv)
        ptb = ratio(i.get("marketCap"), tbv) if currency == i.get("financialCurrency") else None
        passed = sum([rote is not None and rote >= 0.12, ptb is not None and ptb <= 1.5])
        out.update(type="bank", passed=f"{passed}/2", candidate=passed == 2,
                   rote_pct=rote and round(rote * 100, 1), price_to_tbv=ptb and round(ptb, 2),
                   note="Check CET1, NIM, cost-to-income and loan losses in the annual report")
        return out

    ebit = first(row(inc, "EBIT"))
    interest = first(row(inc, "Interest Expense"))
    tax = first(row(inc, "Tax Rate For Calcs"))
    invested = first(row(bs, "Invested Capital"))
    roic = ratio(ebit * (1 - (tax if tax is not None else 0.25)) if ebit is not None else None, invested)
    debt, cash, ebitda = i.get("totalDebt"), i.get("totalCash"), i.get("ebitda")
    nd = ratio(debt - cash if debt is not None and cash is not None else None, ebitda)
    cover = ratio(ebit, abs(interest) if interest else None)
    margin = i.get("operatingMargins")
    fcf = row(cf, "Free Cash Flow")
    growth = None
    if len(fcf) >= 3 and fcf.iloc[0] > 0 and fcf.iloc[-1] > 0:   # Yahoo usually gives 4 years
        growth = (fcf.iloc[0] / fcf.iloc[-1]) ** (1 / (len(fcf) - 1)) - 1

    tests = [roe is not None and roe >= 0.15, roic is not None and roic >= 0.12,
             nd is not None and nd <= 2.5, cover is not None and cover >= 5,
             margin is not None and margin >= 0.15, growth is not None and growth >= 0.05]
    safety = None
    shares = i.get("sharesOutstanding")
    if len(fcf) and shares and currency == i.get("financialCurrency"):
        avg = float(fcf.iloc[:3].mean()) / shares
        if avg > 0:
            g = min(max(growth or 0, 0), 0.10)                   # cap optimism
            safety = (1 - price / value_per_share(avg, g)) * 100
    passed = sum(tests)
    out.update(type="company", passed=f"{passed}/6",
               safety_margin_pct=None if safety is None else round(safety),
               candidate=passed >= MIN_PASS and safety is not None and safety >= SAFETY,
               roe_pct=roe and round(roe * 100, 1), roic_pct=roic and round(roic * 100, 1),
               net_debt_ebitda=nd and round(nd, 2))
    return out

def main():
    tickers = SAMPLE
    if len(sys.argv) > 1:
        with open(sys.argv[1]) as f:
            tickers = [x.strip() for x in f if x.strip()]
    results = []
    for n, tk in enumerate(tickers, 1):
        print(f"{n}/{len(tickers)} {tk}")
        try:
            results.append(screen(tk))
        except Exception as e:
            results.append({"ticker": tk, "candidate": False, "note": f"Could not screen: {e}"})
        time.sleep(1)                                            # go easy on the free service
    df = pd.DataFrame(results).sort_values("candidate", ascending=False)
    df.to_csv("screen_results.csv", index=False)
    found = df[df["candidate"] == True]
    print("\nCandidates:\n" + (found.to_string(index=False) if len(found) else "None met the criteria."))
    print("\nAll results saved to screen_results.csv")

if __name__ == "__main__":
    main()
