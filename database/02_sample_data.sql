-- ============================================================
--  Stock Market Portfolio Management System
--  File 2: Sample Data (DML — INSERT statements)
--  All stock prices are SIMULATED FOR DEMO ONLY
-- ============================================================

USE stocksim_db;

-- -------------------------------------------------------
-- 1. SECTORS  (8 rows)
-- -------------------------------------------------------
INSERT INTO sectors (sector_name, description) VALUES
('Information Technology',  'Software, IT services, and tech companies listed on NSE/BSE'),
('Banking & Finance',       'Public and private sector banks, NBFCs, and financial services'),
('Pharmaceuticals',         'Drug manufacturers, biotech, and healthcare product companies'),
('Energy & Oil',            'Petroleum, natural gas, power generation, and refining companies'),
('Consumer Goods',          'FMCG, household products, food & beverages brands'),
('Automobile',              'Car manufacturers, two-wheelers, commercial vehicle makers'),
('Metals & Mining',         'Steel, aluminium, copper, and mining companies'),
('Telecommunications',      'Mobile network operators, internet service providers, telecom infra');

-- -------------------------------------------------------
-- 2. USERS  (1 row — Arjun Kumar)
-- -------------------------------------------------------
INSERT INTO users (user_id, username, email, full_name, phone, date_of_birth, created_at, balance) VALUES
(1, 'arjun_kumar', 'arjun.kumar@email.com', 'Arjun Kumar',
 '+91-9876543210', '1998-03-15', '2024-01-10 09:00:00', 26260.00);

-- -------------------------------------------------------
-- 3. COMPANIES  (15 rows)
-- -------------------------------------------------------
INSERT INTO companies (symbol, company_name, sector_id, market_cap, pe_ratio, description) VALUES
-- IT Sector (sector_id=1)
('TCS',        'Tata Consultancy Services Ltd',    1, 1420000.00, 30.25, 'India\'s largest IT services and consulting company'),
('INFY',       'Infosys Ltd',                      1,  620000.00, 25.10, 'Global leader in next-generation digital services and consulting'),
('WIPRO',      'Wipro Ltd',                        1,  270000.00, 22.80, 'Leading global IT, consulting and business process services company'),

-- Banking (sector_id=2)
('HDFCBANK',   'HDFC Bank Ltd',                    2, 1180000.00, 18.50, 'India\'s largest private sector bank by assets'),
('ICICIBANK',  'ICICI Bank Ltd',                   2,  730000.00, 17.30, 'Second largest private-sector bank in India'),
('SBIN',       'State Bank of India',              2,  680000.00, 10.20, 'India\'s largest public sector bank and financial services company'),

-- Pharma (sector_id=3)
('SUNPHARMA',  'Sun Pharmaceutical Industries Ltd',3,  310000.00, 32.40, 'India\'s largest and world\'s 4th largest specialty generic pharma company'),
('DRREDDY',    'Dr. Reddy\'s Laboratories Ltd',    3,   92000.00, 19.70, 'Integrated global pharmaceutical company'),

-- Energy (sector_id=4)
('RELIANCE',   'Reliance Industries Ltd',          4, 1980000.00, 28.60, 'India\'s largest conglomerate — petrochemicals, refining, oil, telecom, retail'),

-- Consumer Goods (sector_id=5)
('HINDUNILVR', 'Hindustan Unilever Ltd',           5,  580000.00, 55.20, 'India\'s largest FMCG company — soaps, detergents, personal care'),
('ITC',        'ITC Ltd',                          5,  540000.00, 26.80, 'Diversified conglomerate with cigarettes, FMCG, hotels, paper, agribusiness'),

-- Auto (sector_id=6)
('TATAMOTORS', 'Tata Motors Ltd',                  6,  310000.00, 12.40, 'India\'s largest automobile company, also owns Jaguar Land Rover'),
('MARUTI',     'Maruti Suzuki India Ltd',           6,  360000.00, 28.90, 'India\'s largest passenger vehicle manufacturer by volume'),

-- Metals (sector_id=7)
('TATASTEEL',  'Tata Steel Ltd',                   7,  165000.00,  8.30, 'One of the world\'s leading steel producers'),

-- Telecom (sector_id=8)
('BHARTIARTL', 'Bharti Airtel Ltd',                8,  890000.00, 72.50, 'India\'s leading telecom company with presence in 18 countries');

-- -------------------------------------------------------
-- 4. STOCK PRICES  (7 trading days × 15 companies = 105 rows)
--    SIMULATED PRICES FOR DEMO ONLY
-- -------------------------------------------------------

-- ---- TCS (company_id=1) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(1,'2024-10-21',3820.00,3852.50,3870.00,3810.00,1245000,TRUE),
(1,'2024-10-22',3852.50,3831.00,3865.00,3820.00,1102000,TRUE),
(1,'2024-10-23',3831.00,3880.00,3895.00,3825.00,1380000,TRUE),
(1,'2024-10-24',3880.00,3865.00,3900.00,3850.00, 980000,TRUE),
(1,'2024-10-25',3865.00,3910.00,3925.00,3858.00,1560000,TRUE),
(1,'2024-10-28',3910.00,3895.00,3930.00,3880.00,1090000,TRUE),
(1,'2024-10-29',3895.00,3920.00,3940.00,3885.00,1320000,TRUE);

-- ---- INFY (company_id=2) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(2,'2024-10-21',1525.00,1548.30,1560.00,1520.00,2100000,TRUE),
(2,'2024-10-22',1548.30,1535.00,1552.00,1528.00,1850000,TRUE),
(2,'2024-10-23',1535.00,1562.00,1575.00,1530.00,2200000,TRUE),
(2,'2024-10-24',1562.00,1558.00,1580.00,1545.00,1970000,TRUE),
(2,'2024-10-25',1558.00,1590.00,1598.00,1550.00,2400000,TRUE),
(2,'2024-10-28',1590.00,1580.00,1605.00,1572.00,1760000,TRUE),
(2,'2024-10-29',1580.00,1605.00,1618.00,1575.00,2050000,TRUE);

-- ---- WIPRO (company_id=3) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(3,'2024-10-21', 462.00, 468.50, 472.00, 459.00,4200000,TRUE),
(3,'2024-10-22', 468.50, 465.00, 470.00, 462.00,3800000,TRUE),
(3,'2024-10-23', 465.00, 471.00, 475.50, 463.00,4100000,TRUE),
(3,'2024-10-24', 471.00, 469.00, 476.00, 466.00,3600000,TRUE),
(3,'2024-10-25', 469.00, 478.00, 480.00, 467.00,4500000,TRUE),
(3,'2024-10-28', 478.00, 474.00, 482.00, 470.00,3900000,TRUE),
(3,'2024-10-29', 474.00, 480.50, 485.00, 472.00,4300000,TRUE);

-- ---- HDFCBANK (company_id=4) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(4,'2024-10-21',1620.00,1638.00,1645.00,1615.00,5200000,TRUE),
(4,'2024-10-22',1638.00,1628.00,1642.00,1622.00,4800000,TRUE),
(4,'2024-10-23',1628.00,1650.00,1658.00,1624.00,5600000,TRUE),
(4,'2024-10-24',1650.00,1645.00,1662.00,1638.00,4500000,TRUE),
(4,'2024-10-25',1645.00,1668.00,1675.00,1640.00,6100000,TRUE),
(4,'2024-10-28',1668.00,1660.00,1678.00,1652.00,5000000,TRUE),
(4,'2024-10-29',1660.00,1672.00,1680.00,1655.00,5400000,TRUE);

-- ---- ICICIBANK (company_id=5) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(5,'2024-10-21',1048.00,1062.00,1068.00,1042.00,7800000,TRUE),
(5,'2024-10-22',1062.00,1055.00,1066.00,1049.00,7100000,TRUE),
(5,'2024-10-23',1055.00,1075.00,1080.00,1050.00,8200000,TRUE),
(5,'2024-10-24',1075.00,1070.00,1082.00,1062.00,6900000,TRUE),
(5,'2024-10-25',1070.00,1088.00,1095.00,1065.00,8800000,TRUE),
(5,'2024-10-28',1088.00,1082.00,1098.00,1076.00,7500000,TRUE),
(5,'2024-10-29',1082.00,1092.00,1100.00,1078.00,7900000,TRUE);

-- ---- SBIN (company_id=6) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(6,'2024-10-21', 812.00, 822.50, 828.00, 808.00,12000000,TRUE),
(6,'2024-10-22', 822.50, 816.00, 826.00, 812.00,11200000,TRUE),
(6,'2024-10-23', 816.00, 830.00, 835.00, 812.00,12800000,TRUE),
(6,'2024-10-24', 830.00, 826.00, 838.00, 820.00,10500000,TRUE),
(6,'2024-10-25', 826.00, 840.00, 845.00, 822.00,13500000,TRUE),
(6,'2024-10-28', 840.00, 835.00, 848.00, 830.00,11800000,TRUE),
(6,'2024-10-29', 835.00, 843.00, 850.00, 831.00,12200000,TRUE);

-- ---- SUNPHARMA (company_id=7) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(7,'2024-10-21',1580.00,1598.00,1605.00,1575.00,1900000,TRUE),
(7,'2024-10-22',1598.00,1588.00,1602.00,1582.00,1750000,TRUE),
(7,'2024-10-23',1588.00,1610.00,1618.00,1584.00,2100000,TRUE),
(7,'2024-10-24',1610.00,1605.00,1622.00,1598.00,1820000,TRUE),
(7,'2024-10-25',1605.00,1625.00,1632.00,1600.00,2300000,TRUE),
(7,'2024-10-28',1625.00,1618.00,1635.00,1610.00,1980000,TRUE),
(7,'2024-10-29',1618.00,1630.00,1642.00,1612.00,2150000,TRUE);

-- ---- DRREDDY (company_id=8) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(8,'2024-10-21',6420.00,6480.00,6510.00,6400.00, 480000,TRUE),
(8,'2024-10-22',6480.00,6455.00,6492.00,6440.00, 420000,TRUE),
(8,'2024-10-23',6455.00,6510.00,6530.00,6445.00, 520000,TRUE),
(8,'2024-10-24',6510.00,6495.00,6540.00,6480.00, 390000,TRUE),
(8,'2024-10-25',6495.00,6550.00,6568.00,6488.00, 580000,TRUE),
(8,'2024-10-28',6550.00,6530.00,6572.00,6515.00, 430000,TRUE),
(8,'2024-10-29',6530.00,6565.00,6585.00,6520.00, 490000,TRUE);

-- ---- RELIANCE (company_id=9) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(9,'2024-10-21',2920.00,2948.00,2962.00,2912.00,6500000,TRUE),
(9,'2024-10-22',2948.00,2932.00,2955.00,2924.00,5800000,TRUE),
(9,'2024-10-23',2932.00,2965.00,2978.00,2928.00,7200000,TRUE),
(9,'2024-10-24',2965.00,2958.00,2980.00,2945.00,5500000,TRUE),
(9,'2024-10-25',2958.00,2988.00,2998.00,2950.00,8000000,TRUE),
(9,'2024-10-28',2988.00,2972.00,3002.00,2962.00,6100000,TRUE),
(9,'2024-10-29',2972.00,2992.00,3010.00,2968.00,6800000,TRUE);

-- ---- HINDUNILVR (company_id=10) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(10,'2024-10-21',2410.00,2428.00,2440.00,2402.00,1500000,TRUE),
(10,'2024-10-22',2428.00,2418.00,2432.00,2410.00,1320000,TRUE),
(10,'2024-10-23',2418.00,2440.00,2452.00,2412.00,1680000,TRUE),
(10,'2024-10-24',2440.00,2435.00,2455.00,2425.00,1250000,TRUE),
(10,'2024-10-25',2435.00,2458.00,2465.00,2428.00,1820000,TRUE),
(10,'2024-10-28',2458.00,2448.00,2468.00,2440.00,1420000,TRUE),
(10,'2024-10-29',2448.00,2462.00,2472.00,2442.00,1550000,TRUE);

-- ---- ITC (company_id=11) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(11,'2024-10-21', 478.00, 484.50, 488.00, 475.00,15000000,TRUE),
(11,'2024-10-22', 484.50, 480.00, 486.00, 478.00,13500000,TRUE),
(11,'2024-10-23', 480.00, 488.00, 492.00, 477.00,16200000,TRUE),
(11,'2024-10-24', 488.00, 485.00, 494.00, 482.00,12800000,TRUE),
(11,'2024-10-25', 485.00, 492.00, 496.00, 482.00,17500000,TRUE),
(11,'2024-10-28', 492.00, 489.00, 498.00, 486.00,14200000,TRUE),
(11,'2024-10-29', 489.00, 495.00, 500.00, 486.00,15800000,TRUE);

-- ---- TATAMOTORS (company_id=12) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(12,'2024-10-21', 810.00, 822.00, 828.00, 806.00,9800000,TRUE),
(12,'2024-10-22', 822.00, 815.00, 826.00, 810.00,8900000,TRUE),
(12,'2024-10-23', 815.00, 832.00, 838.00, 812.00,10500000,TRUE),
(12,'2024-10-24', 832.00, 828.00, 840.00, 820.00,8200000,TRUE),
(12,'2024-10-25', 828.00, 845.00, 850.00, 824.00,11800000,TRUE),
(12,'2024-10-28', 845.00, 838.00, 852.00, 832.00,9500000,TRUE),
(12,'2024-10-29', 838.00, 848.00, 856.00, 834.00,10200000,TRUE);

-- ---- MARUTI (company_id=13) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(13,'2024-10-21',10800.00,10920.00,10980.00,10750.00, 480000,TRUE),
(13,'2024-10-22',10920.00,10862.00,10935.00,10820.00, 420000,TRUE),
(13,'2024-10-23',10862.00,10985.00,11020.00,10845.00, 560000,TRUE),
(13,'2024-10-24',10985.00,10945.00,11010.00,10920.00, 390000,TRUE),
(13,'2024-10-25',10945.00,11080.00,11120.00,10930.00, 620000,TRUE),
(13,'2024-10-28',11080.00,11025.00,11105.00,10998.00, 445000,TRUE),
(13,'2024-10-29',11025.00,11095.00,11140.00,11010.00, 510000,TRUE);

-- ---- TATASTEEL (company_id=14) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(14,'2024-10-21', 148.00, 150.50, 152.00, 147.00,28000000,TRUE),
(14,'2024-10-22', 150.50, 149.00, 151.50, 147.50,25000000,TRUE),
(14,'2024-10-23', 149.00, 152.00, 153.50, 148.00,30000000,TRUE),
(14,'2024-10-24', 152.00, 151.00, 153.80, 149.50,22000000,TRUE),
(14,'2024-10-25', 151.00, 154.00, 155.00, 150.00,32000000,TRUE),
(14,'2024-10-28', 154.00, 153.00, 155.50, 151.50,26000000,TRUE),
(14,'2024-10-29', 153.00, 155.00, 156.00, 152.00,28500000,TRUE);

-- ---- BHARTIARTL (company_id=15) ----
INSERT INTO stock_prices (company_id, price_date, open_price, close_price, high_price, low_price, volume, is_simulated) VALUES
(15,'2024-10-21',1620.00,1638.00,1645.00,1615.00,4200000,TRUE),
(15,'2024-10-22',1638.00,1628.00,1642.00,1622.00,3800000,TRUE),
(15,'2024-10-23',1628.00,1650.00,1658.00,1624.00,4600000,TRUE),
(15,'2024-10-24',1650.00,1645.00,1662.00,1638.00,3500000,TRUE),
(15,'2024-10-25',1645.00,1668.00,1675.00,1640.00,5100000,TRUE),
(15,'2024-10-28',1668.00,1660.00,1678.00,1652.00,4000000,TRUE),
(15,'2024-10-29',1660.00,1672.00,1680.00,1655.00,4400000,TRUE);

-- -------------------------------------------------------
-- 5. HOLDINGS for user_id=1 (Arjun Kumar)
--    TCS:5 | HDFCBANK:10 | RELIANCE:3 | SUNPHARMA:8 | TATAMOTORS:15
-- -------------------------------------------------------
INSERT INTO holdings (user_id, company_id, quantity, avg_purchase_price) VALUES
(1,  1, 5,  3750.00),   -- TCS
(1,  4, 10, 1590.00),   -- HDFCBANK
(1,  9, 3,  2880.00),   -- RELIANCE
(1,  7, 8,  1545.00),   -- SUNPHARMA
(1, 12, 15,  798.00);   -- TATAMOTORS

-- -------------------------------------------------------
-- 6. TRANSACTIONS (7 rows for user_id=1)
-- -------------------------------------------------------
INSERT INTO transactions (user_id, company_id, transaction_type, quantity, price_per_share, total_amount, transaction_date, notes) VALUES
(1,  1, 'BUY',  5, 3750.00,  18750.00, '2024-09-05 10:32:00', 'Initial purchase of TCS shares'),
(1,  4, 'BUY', 10, 1590.00,  15900.00, '2024-09-10 11:15:00', 'HDFC Bank strong fundamentals'),
(1,  9, 'BUY',  3, 2880.00,   8640.00, '2024-09-18 14:22:00', 'Reliance — diversified bet'),
(1,  7, 'BUY',  8, 1545.00,  12360.00, '2024-09-25 09:45:00', 'Sun Pharma bullish trend'),
(1, 12, 'BUY', 15,  798.00,  11970.00, '2024-10-02 10:05:00', 'Tata Motors EV story'),
(1,  2, 'BUY',  5, 1520.00,   7600.00, '2024-10-08 11:30:00', 'Infosys quarterly results positive'),
(1,  2, 'SELL', 5, 1580.00,   7900.00, '2024-10-15 15:10:00', 'Booked profit on Infosys');

-- -------------------------------------------------------
-- 7. WATCHLIST (3 entries for user_id=1)
-- -------------------------------------------------------
INSERT INTO watchlist (user_id, company_id, added_date) VALUES
(1,  2, '2024-10-20 08:30:00'),   -- INFY
(1, 15, '2024-10-21 09:00:00'),   -- BHARTIARTL
(1, 11, '2024-10-22 10:15:00');   -- ITC

-- -------------------------------------------------------
-- 8. MUTUAL FUNDS (6 rows)
-- -------------------------------------------------------
INSERT INTO mutual_funds (fund_name, fund_category, nav, returns_1y, returns_3y, returns_5y, risk_level, min_sip_amount) VALUES
('Mirae Asset Large Cap Fund',         'Large Cap',      82.45, 18.50, 22.30, 19.80, 'Moderate', 1000.00),
('Axis Small Cap Fund',                'Small Cap',      68.12, 32.40, 28.10, 26.50, 'High',     500.00),
('HDFC Balanced Advantage Fund',       'Hybrid',         52.78, 15.20, 17.80, 16.40, 'Moderate', 500.00),
('SBI Nifty Index Fund',               'Index',          42.30, 17.90, 21.50, 18.20, 'Low',      500.00),
('Parag Parikh Flexi Cap Fund',        'Flexi Cap',      72.55, 24.10, 25.60, 22.90, 'Moderate', 1000.00),
('Nippon India Liquid Fund',           'Liquid',        5432.10,  7.20,  6.80,  6.50, 'Low',      500.00);

-- -------------------------------------------------------
-- 9. SIP INVESTMENTS (2 rows for user_id=1)
-- -------------------------------------------------------
INSERT INTO sip_investments (user_id, fund_id, monthly_amount, start_date, status, total_invested, instalments_paid) VALUES
(1, 1, 2000.00, '2024-04-01', 'Active', 14000.00, 7),
(1, 5, 1500.00, '2024-06-01', 'Active',  7500.00, 5);

-- -------------------------------------------------------
-- 10. DIVIDENDS (3 rows for user_id=1)
-- -------------------------------------------------------
INSERT INTO dividends (user_id, company_id, amount_per_share, total_amount, payment_date, quantity_held) VALUES
(1,  1, 10.00,  50.00, '2024-07-15', 5),   -- TCS dividend
(1,  4,  5.00,  50.00, '2024-08-20', 10),  -- HDFCBANK dividend
(1, 11,  6.50,  97.50, '2024-09-30', 15);  -- ITC (sold, but dividend captured)

-- -------------------------------------------------------
-- 11. INVESTMENT GOALS (3 rows for user_id=1)
-- -------------------------------------------------------
INSERT INTO investment_goals (user_id, goal_name, target_amount, current_amount, target_date, icon, status) VALUES
(1, 'Dream Vacation to Europe', 200000.00,  45000.00, '2025-12-31', '✈️', 'Active'),
(1, 'New Laptop & Gadgets',      80000.00,  80000.00, '2024-06-30', '💻', 'Completed'),
(1, 'Emergency Fund',           300000.00, 120000.00, '2026-03-31', '🛡️', 'Active');

-- ============================================================
-- Sample data loaded successfully.
-- ============================================================
