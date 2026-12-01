# 01 — Project Abstract & Problem Statement

## Abstract

**InvestIQ – Stock Portfolio Management System** is a full-stack web application for individual investors in India who want one honest, simple place to record and review their holdings. It combines a React + Vite frontend, a Flask REST API and a normalized MySQL 8 database. Users register and log in with bcrypt-hashed passwords and JWT tokens; every portfolio, transaction, dividend, goal, SIP and watchlist row is isolated by investor.

The application records manual BUY/SELL trades, SIP instalments and dividends, calculates average cost, realised and unrealised P&L with the help of database triggers, and displays allocation and valuation charts drawn **only** from recorded price snapshots. It does not place real orders, process payments or claim to show live prices.

## Problem statement

Retail investors hold stocks, mutual funds and other instruments across several platforms. Spreadsheets and paper records make it difficult to:

1. Consolidate holdings and see one portfolio view.
2. Maintain average cost and realised P&L after partial sales.
3. Keep a trustworthy history of prices and portfolio value over time.
4. Record dividends separately from sale profits.
5. Track mutual fund SIPs without processing real bank payments.
6. Monitor progress toward savings goals.
7. Know which price is real, manually entered, legacy sample data or unavailable.

## Proposed solution

A web-based tracker that:

- consolidates all investment records in one authenticated database;
- calculates quantities, average cost, unrealised P&L and realised P&L automatically;
- records manual price edits with a timestamp and source label, preserving average cost;
- tracks SIP plans and manual instalments as linked BUY transactions;
- tracks dividends and investment goals with full CRUD;
- searches a large catalogue with server-side pagination, filters and sorting;
- imports official AMFI NAVs and NSE listing data without inventing values;
- displays charts only from data the user or importer actually recorded.

## Objectives

1. Design a normalized MySQL schema with views, stored procedures and triggers that preserve existing records.
2. Build a responsive React UI with clear labels and beginner-friendly explanations.
3. Implement validated BUY/SELL recording with available-quantity checks and no negative holdings.
4. Separate unrealised P&L, realised P&L and dividend income in every summary.
5. Move goals and SIPs from browser state into persistent, investor-scoped tables.
6. Import verified catalogue data while admitting gaps honestly (`NULL` + `UNAVAILABLE`).
7. Provide backend tests and a safe cleanup path for test rows.

## Scope

| Module | Description |
|---|---|
| Dashboard | Summary cards, recorded valuation chart, allocation chart |
| Asset Catalogue | Paginated search across NSE, MF, index, gold, forex and custom instruments |
| Buy / Sell | Manual trade recording with confirmation and validation |
| Portfolio | Holdings, source-labelled prices and separated P&L metrics |
| Analytics | Recorded valuation history and realised-P&L-by-month |
| Transactions | Filterable complete trade history |
| Watchlist | Investor-scoped tracked instruments |
| Mutual Funds & SIPs | AMFI NAV catalogue, SIP plans and manual instalments |
| Dividends | Dividend income records |
| Goals | Targets and progress tracking |
| Settings | Data sources, catalogue counts and limitations |

## Out of scope

- Live or real-time price feeds (no licensed feed is connected).
- Real money transfers, payment gateways, bank mandates or broker orders.
- Tax computation (STCG/LTCG).
- Mobile apps and full market coverage (BSE bulk and ETF/index-fund bulk feeds were not reachable).
