-- ============================================================
--  Stock Market Portfolio Management System
--  File 1: Database Schema (DDL)
--  Author : College Project
--  Engine : MySQL 8.x | InnoDB | utf8mb4
--  Normal Form: Third Normal Form (3NF)
-- ============================================================

-- -------------------------------------------------------
-- Create & select the database
-- -------------------------------------------------------
CREATE DATABASE IF NOT EXISTS stocksim_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE stocksim_db;

-- -------------------------------------------------------
-- Drop tables in reverse dependency order (safe re-run)
-- -------------------------------------------------------
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS investment_goals;
DROP TABLE IF EXISTS dividends;
DROP TABLE IF EXISTS sip_investments;
DROP TABLE IF EXISTS mutual_funds;
DROP TABLE IF EXISTS watchlist;
DROP TABLE IF EXISTS transactions;
DROP TABLE IF EXISTS holdings;
DROP TABLE IF EXISTS stock_prices;
DROP TABLE IF EXISTS companies;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS sectors;
SET FOREIGN_KEY_CHECKS = 1;

-- ===========================================================
-- TABLE 1: sectors
--   Stores market sector information.
--   Normalised so company records don't repeat sector text.
-- ===========================================================
CREATE TABLE sectors (
    sector_id    INT           NOT NULL AUTO_INCREMENT,
    sector_name  VARCHAR(100)  NOT NULL,
    description  TEXT,

    CONSTRAINT pk_sectors PRIMARY KEY (sector_id),
    CONSTRAINT uq_sector_name UNIQUE (sector_name)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Market sector master data';

-- ===========================================================
-- TABLE 2: users
--   Registered investors. Balance tracks cash available.
-- ===========================================================
CREATE TABLE users (
    user_id       INT            NOT NULL AUTO_INCREMENT,
    username      VARCHAR(50)    NOT NULL,
    email         VARCHAR(150)   NOT NULL,
    full_name     VARCHAR(150)   NOT NULL,
    phone         VARCHAR(20),
    date_of_birth DATE,
    created_at    DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    balance       DECIMAL(15,2)  NOT NULL DEFAULT 0.00,

    CONSTRAINT pk_users         PRIMARY KEY (user_id),
    CONSTRAINT uq_username      UNIQUE (username),
    CONSTRAINT uq_email         UNIQUE (email),
    CONSTRAINT chk_balance      CHECK  (balance >= 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Investor / user accounts';

-- ===========================================================
-- TABLE 3: companies
--   Listed companies (stocks). Links to sectors via FK.
-- ===========================================================
CREATE TABLE companies (
    company_id    INT             NOT NULL AUTO_INCREMENT,
    symbol        VARCHAR(20)     NOT NULL,
    company_name  VARCHAR(200)    NOT NULL,
    sector_id     INT             NOT NULL,
    market_cap    DECIMAL(20,2),
    pe_ratio      DECIMAL(8,2),
    description   TEXT,

    CONSTRAINT pk_companies      PRIMARY KEY (company_id),
    CONSTRAINT uq_symbol         UNIQUE (symbol),
    CONSTRAINT fk_company_sector FOREIGN KEY (sector_id)
        REFERENCES sectors (sector_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT chk_pe_ratio      CHECK (pe_ratio IS NULL OR pe_ratio > 0),
    CONSTRAINT chk_market_cap    CHECK (market_cap IS NULL OR market_cap >= 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'NSE/BSE listed companies';

-- ===========================================================
-- TABLE 4: stock_prices
--   Historical / simulated daily OHLCV data per company.
--   Separated from companies to avoid repeating groups (1NF/2NF).
-- ===========================================================
CREATE TABLE stock_prices (
    price_id      INT             NOT NULL AUTO_INCREMENT,
    company_id    INT             NOT NULL,
    price_date    DATE            NOT NULL,
    open_price    DECIMAL(10,2)   NOT NULL,
    close_price   DECIMAL(10,2)   NOT NULL,
    high_price    DECIMAL(10,2)   NOT NULL,
    low_price     DECIMAL(10,2)   NOT NULL,
    volume        BIGINT          NOT NULL DEFAULT 0,
    is_simulated  BOOLEAN         NOT NULL DEFAULT FALSE,

    CONSTRAINT pk_stock_prices       PRIMARY KEY (price_id),
    CONSTRAINT uq_company_date       UNIQUE (company_id, price_date),
    CONSTRAINT fk_price_company      FOREIGN KEY (company_id)
        REFERENCES companies (company_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT chk_high_low          CHECK (high_price >= low_price),
    CONSTRAINT chk_open_positive     CHECK (open_price > 0),
    CONSTRAINT chk_close_positive    CHECK (close_price > 0),
    CONSTRAINT chk_volume_positive   CHECK (volume >= 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Daily OHLCV stock price data (may be simulated)';

-- ===========================================================
-- TABLE 5: holdings
--   Current stock holdings per user.
--   Composite UNIQUE ensures one row per user-company pair.
-- ===========================================================
CREATE TABLE holdings (
    holding_id          INT            NOT NULL AUTO_INCREMENT,
    user_id             INT            NOT NULL,
    company_id          INT            NOT NULL,
    quantity            INT            NOT NULL DEFAULT 0,
    avg_purchase_price  DECIMAL(10,2)  NOT NULL DEFAULT 0.00,

    CONSTRAINT pk_holdings         PRIMARY KEY (holding_id),
    CONSTRAINT uq_user_company     UNIQUE (user_id, company_id),
    CONSTRAINT fk_holding_user     FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_holding_company  FOREIGN KEY (company_id)
        REFERENCES companies (company_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT chk_quantity        CHECK (quantity >= 0),
    CONSTRAINT chk_avg_price       CHECK (avg_purchase_price >= 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Current equity holdings of each user';

-- ===========================================================
-- TABLE 6: transactions
--   Immutable ledger of every buy/sell trade.
-- ===========================================================
CREATE TABLE transactions (
    transaction_id    INT             NOT NULL AUTO_INCREMENT,
    user_id           INT             NOT NULL,
    company_id        INT             NOT NULL,
    transaction_type  ENUM('BUY','SELL') NOT NULL,
    quantity          INT             NOT NULL,
    price_per_share   DECIMAL(10,2)   NOT NULL,
    total_amount      DECIMAL(15,2)   NOT NULL,
    transaction_date  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes             TEXT,

    CONSTRAINT pk_transactions       PRIMARY KEY (transaction_id),
    CONSTRAINT fk_txn_user           FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT fk_txn_company        FOREIGN KEY (company_id)
        REFERENCES companies (company_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT chk_txn_quantity      CHECK (quantity > 0),
    CONSTRAINT chk_txn_price         CHECK (price_per_share > 0),
    CONSTRAINT chk_txn_total         CHECK (total_amount > 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Immutable trade ledger (BUY / SELL)';

-- ===========================================================
-- TABLE 7: watchlist
--   Stocks a user is tracking but hasn't bought yet.
--   UNIQUE prevents duplicate entries.
-- ===========================================================
CREATE TABLE watchlist (
    watchlist_id  INT       NOT NULL AUTO_INCREMENT,
    user_id       INT       NOT NULL,
    company_id    INT       NOT NULL,
    added_date    DATETIME  NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT pk_watchlist        PRIMARY KEY (watchlist_id),
    CONSTRAINT uq_watchlist_entry  UNIQUE (user_id, company_id),
    CONSTRAINT fk_watch_user       FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_watch_company    FOREIGN KEY (company_id)
        REFERENCES companies (company_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'User watchlist (stocks under observation)';

-- ===========================================================
-- TABLE 8: mutual_funds
--   Mutual fund master data.
-- ===========================================================
CREATE TABLE mutual_funds (
    fund_id        INT             NOT NULL AUTO_INCREMENT,
    fund_name      VARCHAR(200)    NOT NULL,
    fund_category  VARCHAR(100)    NOT NULL,
    nav            DECIMAL(10,4)   NOT NULL,
    returns_1y     DECIMAL(6,2),
    returns_3y     DECIMAL(6,2),
    returns_5y     DECIMAL(6,2),
    risk_level     ENUM('Low','Moderate','High') NOT NULL DEFAULT 'Moderate',
    min_sip_amount DECIMAL(10,2)   NOT NULL DEFAULT 500.00,

    CONSTRAINT pk_mutual_funds    PRIMARY KEY (fund_id),
    CONSTRAINT chk_nav_positive   CHECK (nav > 0),
    CONSTRAINT chk_min_sip        CHECK (min_sip_amount > 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Mutual fund product catalogue';

-- ===========================================================
-- TABLE 9: sip_investments
--   Systematic Investment Plan (SIP) records per user-fund.
-- ===========================================================
CREATE TABLE sip_investments (
    sip_id             INT             NOT NULL AUTO_INCREMENT,
    user_id            INT             NOT NULL,
    fund_id            INT             NOT NULL,
    monthly_amount     DECIMAL(10,2)   NOT NULL,
    start_date         DATE            NOT NULL,
    status             ENUM('Active','Paused','Cancelled') NOT NULL DEFAULT 'Active',
    total_invested     DECIMAL(15,2)   NOT NULL DEFAULT 0.00,
    instalments_paid   INT             NOT NULL DEFAULT 0,

    CONSTRAINT pk_sip            PRIMARY KEY (sip_id),
    CONSTRAINT fk_sip_user       FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_sip_fund       FOREIGN KEY (fund_id)
        REFERENCES mutual_funds (fund_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT chk_sip_amount    CHECK (monthly_amount > 0),
    CONSTRAINT chk_instalments   CHECK (instalments_paid >= 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'SIP subscription records';

-- ===========================================================
-- TABLE 10: dividends
--   Dividend payments received by users for held shares.
-- ===========================================================
CREATE TABLE dividends (
    dividend_id      INT            NOT NULL AUTO_INCREMENT,
    user_id          INT            NOT NULL,
    company_id       INT            NOT NULL,
    amount_per_share DECIMAL(8,2)   NOT NULL,
    total_amount     DECIMAL(12,2)  NOT NULL,
    payment_date     DATE           NOT NULL,
    quantity_held    INT            NOT NULL,

    CONSTRAINT pk_dividends         PRIMARY KEY (dividend_id),
    CONSTRAINT fk_div_user          FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT fk_div_company       FOREIGN KEY (company_id)
        REFERENCES companies (company_id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    CONSTRAINT chk_div_amount       CHECK (amount_per_share > 0),
    CONSTRAINT chk_div_total        CHECK (total_amount > 0),
    CONSTRAINT chk_div_qty          CHECK (quantity_held > 0)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'Dividend income received by users';

-- ===========================================================
-- TABLE 11: investment_goals
--   Financial goals tracked against a target amount.
-- ===========================================================
CREATE TABLE investment_goals (
    goal_id        INT             NOT NULL AUTO_INCREMENT,
    user_id        INT             NOT NULL,
    goal_name      VARCHAR(200)    NOT NULL,
    target_amount  DECIMAL(15,2)   NOT NULL,
    current_amount DECIMAL(15,2)   NOT NULL DEFAULT 0.00,
    target_date    DATE            NOT NULL,
    icon           VARCHAR(50)     DEFAULT '🎯',
    status         ENUM('Active','Completed') NOT NULL DEFAULT 'Active',

    CONSTRAINT pk_goals           PRIMARY KEY (goal_id),
    CONSTRAINT fk_goal_user       FOREIGN KEY (user_id)
        REFERENCES users (user_id)
        ON UPDATE CASCADE
        ON DELETE CASCADE,
    CONSTRAINT chk_target         CHECK (target_amount > 0),
    CONSTRAINT chk_current        CHECK (current_amount >= 0),
    CONSTRAINT chk_goal_date      CHECK (target_date > '2020-01-01')
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4
  COLLATE = utf8mb4_unicode_ci
  COMMENT = 'User investment goals and progress';

-- ============================================================
-- Schema creation complete.
-- Tables: sectors, users, companies, stock_prices, holdings,
--         transactions, watchlist, mutual_funds, sip_investments,
--         dividends, investment_goals
-- ============================================================
