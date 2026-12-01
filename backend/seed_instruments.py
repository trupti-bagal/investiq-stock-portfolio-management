import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from db import query

# (company_name, sector, industry, symbol, exchange, price, asset_category)
instruments = [
 # Equities (new relative to DB's existing 8)
 ("Wipro Ltd", "Information Technology", "IT Services", "WIPRO", "NSE", 488.60, "Equity"),
 ("HCL Technologies", "Information Technology", "IT Services", "HCLTECH", "NSE", 1598.90, "Equity"),
 ("Tech Mahindra", "Information Technology", "IT Services", "TECHM", "NSE", 1523.40, "Equity"),
 ("ICICI Bank Ltd", "Financial Services", "Banking", "ICICIBANK", "NSE", 1156.80, "Equity"),
 ("State Bank of India", "Financial Services", "Banking", "SBIN", "NSE", 789.40, "Equity"),
 ("Axis Bank Ltd", "Financial Services", "Banking", "AXISBANK", "NSE", 1067.50, "Equity"),
 ("Kotak Mahindra Bank", "Financial Services", "Banking", "KOTAKBANK", "NSE", 1834.20, "Equity"),
 ("Dr Reddy's Laboratories", "Healthcare", "Pharmaceuticals", "DRREDDY", "NSE", 6284.50, "Equity"),
 ("Cipla Ltd", "Healthcare", "Pharmaceuticals", "CIPLA", "NSE", 1538.70, "Equity"),
 ("Oil & Natural Gas Corp", "Energy", "Oil & Gas", "ONGC", "NSE", 264.80, "Equity"),
 ("Hindustan Unilever", "Fast-Moving Consumer Goods", "Consumer Goods", "HINDUNILVR", "NSE", 2645.30, "Equity"),
 ("Nestle India Ltd", "Fast-Moving Consumer Goods", "Consumer Goods", "NESTLEIND", "NSE", 22450.60, "Equity"),
 ("Maruti Suzuki India", "Automobile", "Automotive", "MARUTI", "NSE", 12384.50, "Equity"),
 ("Mahindra & Mahindra", "Automobile", "Automotive", "M&M", "NSE", 2845.70, "Equity"),
 ("Tata Steel Ltd", "Metals & Mining", "Steel", "TATASTEEL", "NSE", 162.40, "Equity"),
 ("JSW Steel Ltd", "Metals & Mining", "Steel", "JSWSTEEL", "NSE", 934.60, "Equity"),
 ("Bharti Airtel Ltd", "Telecommunications", "Telecom", "BHARTIARTL", "NSE", 1645.80, "Equity"),
 ("Power Grid Corporation of India", "Infrastructure", "Power", "POWERGRID", "NSE", 312.70, "Equity"),
 ("NTPC Ltd", "Energy", "Power", "NTPC", "NSE", 386.50, "Equity"),
 ("Coal India Ltd", "Metals & Mining", "Mining", "COALINDIA", "NSE", 468.20, "Equity"),
 ("Asian Paints Ltd", "Fast-Moving Consumer Goods", "Consumer Goods", "ASIANPAINT", "NSE", 2894.60, "Equity"),
 ("Bajaj Finance Ltd", "Financial Services", "NBFC", "BAJFINANCE", "NSE", 6842.30, "Equity"),
 ("Titan Company Ltd", "Fast-Moving Consumer Goods", "Consumer Goods", "TITAN", "NSE", 3528.90, "Equity"),
 ("Adani Ports and SEZ Ltd", "Infrastructure", "Ports", "ADANIPORTS", "NSE", 1426.40, "Equity"),
 ("UltraTech Cement Ltd", "Infrastructure", "Cement", "ULTRACEMCO", "NSE", 11240.50, "Equity"),
 ("HDFC Life Insurance Co", "Financial Services", "Insurance", "HDFCLIFE", "NSE", 684.30, "Equity"),
 # Forex
 ("US Dollar / Indian Rupee", "Forex", "Currency Pair", "USDINR", "FOREX", 84.12, "Forex"),
 ("Euro / Indian Rupee", "Forex", "Currency Pair", "EURINR", "FOREX", 91.48, "Forex"),
 ("British Pound / Indian Rupee", "Forex", "Currency Pair", "GBPINR", "FOREX", 107.62, "Forex"),
 ("Japanese Yen / Indian Rupee", "Forex", "Currency Pair", "JPYINR", "FOREX", 0.56, "Forex"),
 ("Euro / US Dollar", "Forex", "Currency Pair", "EURUSD", "FOREX", 1.09, "Forex"),
 ("British Pound / US Dollar", "Forex", "Currency Pair", "GBPUSD", "FOREX", 1.28, "Forex"),
 ("US Dollar / Japanese Yen", "Forex", "Currency Pair", "USDJPY", "FOREX", 150.24, "Forex"),
 # Gold
 ("Gold 24K (per gram)", "Gold", "Physical Gold", "GOLD24K", "MCX", 7250.00, "Gold"),
 ("Gold 22K (per gram)", "Gold", "Physical Gold", "GOLD22K", "MCX", 6648.00, "Gold"),
 ("Gold (per 10 grams)", "Gold", "Physical Gold", "GOLD10G", "MCX", 72500.00, "Gold"),
 ("Gold (per kg)", "Gold", "Physical Gold", "GOLDKG", "MCX", 7250000.00, "Gold"),
 # ETFs
 ("Nippon India ETF Nifty 50 BeES", "ETF", "Index ETF", "NIFTYBEES", "NSE", 268.50, "ETF"),
 ("Nippon India ETF Gold BeES", "ETF", "Gold ETF", "GOLDBEES", "NSE", 58.40, "ETF"),
 ("SBI ETF Nifty 50", "ETF", "Index ETF", "SETFNIF50", "NSE", 242.10, "ETF"),
 ("HDFC Nifty 50 ETF", "ETF", "Index ETF", "HDFCNIFTY", "NSE", 245.80, "ETF"),
 ("ICICI Prudential Nifty 50 ETF", "ETF", "Index ETF", "ICICINIFTY", "NSE", 248.20, "ETF"),
 ("Kotak Nifty 50 ETF", "ETF", "Index ETF", "KOTAKNIFTY", "NSE", 246.50, "ETF"),
 ("Nippon India ETF Junior BeES", "ETF", "Index ETF", "JUNIORBEES", "NSE", 612.30, "ETF"),
 ("Nippon India Silver ETF", "ETF", "Silver ETF", "SILVERBEES", "NSE", 84.60, "ETF"),
]

inserted = 0
for (cname, sector, industry, symbol, exchange, price, cat) in instruments:
    existing = query("SELECT stock_id FROM stock WHERE symbol=%s", (symbol,), fetchone=True)
    if existing:
        continue
    # company
    comp = query("SELECT company_id FROM company WHERE company_name=%s", (cname,), fetchone=True)
    if comp:
        company_id = comp["company_id"]
    else:
        query("INSERT INTO company (company_name, sector, industry) VALUES (%s,%s,%s)", (cname, sector, industry), commit=True)
        comp = query("SELECT company_id FROM company WHERE company_name=%s", (cname,), fetchone=True)
        company_id = comp["company_id"]
    # Never seed a current price: it must be entered manually per investor.
    query("INSERT INTO stock (company_id, symbol, exchange, current_price, asset_category) VALUES (%s,%s,%s,NULL,%s)",
          (company_id, symbol, exchange, cat), commit=True)
    inserted += 1

print("Inserted", inserted, "new instruments")
