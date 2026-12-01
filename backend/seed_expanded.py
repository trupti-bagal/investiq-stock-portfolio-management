import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from db import query

assets = [
 # Indian stocks BSE (duplicate name different exchange)
 ("Reliance Industries Limited", "Energy", "Oil, Gas and Retail", "RELIANCE", "BSE", 1480.00, "Equity"),
 ("Tata Consultancy Services Limited", "Information Technology", "IT Services", "TCS", "BSE", 4125.00, "Equity"),
 ("Infosys Limited", "Information Technology", "IT Services", "INFY", "BSE", 1585.00, "Equity"),
 ("HDFC Bank Limited", "Financial Services", "Banking", "HDFCBANK", "BSE", 965.00, "Equity"),
 # International stocks
 ("Apple Inc.", "Technology", "Consumer Electronics", "AAPL", "NASDAQ", 189.50, "Equity"),
 ("Microsoft Corporation", "Technology", "Software", "MSFT", "NASDAQ", 420.30, "Equity"),
 ("Alphabet Inc.", "Technology", "Internet", "GOOGL", "NASDAQ", 175.20, "Equity"),
 ("Amazon.com Inc.", "Consumer Discretionary", "E-Commerce", "AMZN", "NASDAQ", 185.60, "Equity"),
 ("Tesla Inc.", "Automobile", "Electric Vehicles", "TSLA", "NASDAQ", 245.80, "Equity"),
 ("NVIDIA Corporation", "Technology", "Semiconductors", "NVDA", "NASDAQ", 920.40, "Equity"),
 # Mutual funds (direct/regular)
 ("Mirae Asset Large Cap Fund - Direct Plan", "Mutual Fund", "Large Cap", "MIRAE-LC-D", "MF", 102.45, "Mutual Fund"),
 ("Mirae Asset Large Cap Fund - Regular Plan", "Mutual Fund", "Large Cap", "MIRAE-LC-R", "MF", 100.12, "Mutual Fund"),
 ("SBI Small Cap Fund - Direct Plan", "Mutual Fund", "Small Cap", "SBI-SC-D", "MF", 136.78, "Mutual Fund"),
 ("HDFC Nifty 50 Index Fund - Direct Plan", "Mutual Fund", "Index Fund", "HDFC-N50-D", "MF", 187.34, "Mutual Fund"),
 ("Parag Parikh Flexi Cap Fund - Direct Plan", "Mutual Fund", "Flexi Cap", "PPFCF-D", "MF", 76.32, "Mutual Fund"),
 # ETFs
 ("Nippon India ETF Nifty 50 BeES", "ETF", "Index ETF", "NIFTYBEES", "NSE", 268.50, "ETF"),
 ("Nippon India ETF Gold BeES", "ETF", "Gold ETF", "GOLDBEES", "NSE", 58.40, "ETF"),
 ("SBI ETF Nifty 50", "ETF", "Index ETF", "SETFNIF50", "NSE", 242.10, "ETF"),
 ("HDFC Nifty 50 ETF", "ETF", "Index ETF", "HDFCNIFTY", "NSE", 245.80, "ETF"),
 ("Nippon India Silver ETF", "ETF", "Silver ETF", "SILVERBEES", "NSE", 84.60, "ETF"),
 # Gold
 ("Digital Gold - 24K", "Gold", "Digital Gold", "DGOLD24", "GOLD", 7250.00, "Gold"),
 ("Digital Gold - 22K", "Gold", "Digital Gold", "DGOLD22", "GOLD", 6648.00, "Gold"),
 ("Gold ETF - Nippon", "Gold", "Gold ETF", "GOLDIETF", "NSE", 58.40, "Gold"),
 # Indices
 ("Nifty 50 Index", "Index", "Broad Market", "NIFTY50", "INDEX", 22500.00, "Index"),
 ("Sensex Index", "Index", "Broad Market", "SENSEX", "INDEX", 74000.00, "Index"),
 ("Nifty Bank Index", "Index", "Banking", "BANKNIFTY", "INDEX", 48000.00, "Index"),
]

inserted = 0
for (cname, sector, industry, symbol, exchange, price, cat) in assets:
    existing = query("SELECT stock_id FROM stock WHERE symbol=%s AND exchange=%s", (symbol, exchange), fetchone=True)
    if existing:
        continue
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
print("Inserted", inserted, "assets")