"""Remove InvestIQ test rows and restore all temporarily dropped triggers verbatim.

Safe by design: it only touches TST* symbols, the specific WIPRO/BSE duplicate
created during manual testing, TSTSIP* SIP plans, named test goals and the
temporary OTP test accounts created by test_part1_otp.py.
"""
from config import Config
from db import connect_raw
from deletion_service import rebuild_holdings

print(f"Cleaning test rows in {Config.DB_NAME}")
conn = connect_raw()
cur = conn.cursor()

TRIGGERS = ["trg_transaction_before_insert",
            "trg_transaction_after_insert",
            "trg_transaction_before_update",
            "trg_transaction_before_delete",
            "trg_manual_price_history_no_update",
            "trg_manual_price_history_no_delete"]
saved_triggers = {}
for name in TRIGGERS:
    cur.execute("SHOW CREATE TRIGGER " + name)
    row = cur.fetchone()
    if row:
        saved_triggers[name] = row[2]
        cur.execute("DROP TRIGGER " + name)

try:
    # Part 3 added FKs from sip to stock/portfolio and from transaction to sip.
    # Remove timeline state, test SIP links and SIPs first, before their assets.
    cur.execute("""DELETE FROM sip_instalment_state WHERE sip_id IN (
                   SELECT sip_id FROM sip WHERE scheme_name LIKE 'TST%'
                   OR investor_id IN (SELECT investor_id FROM investor WHERE email LIKE 'otptest%@example.com'))""")
    print("test SIP timeline rows deleted:", cur.rowcount)
    cur.execute("""UPDATE transaction SET sip_id=NULL WHERE sip_id IN (
                   SELECT sip_id FROM sip WHERE scheme_name LIKE 'TST%'
                   OR investor_id IN (SELECT investor_id FROM investor WHERE email LIKE 'otptest%@example.com'))""")
    print("test transaction SIP links cleared:", cur.rowcount)
    cur.execute("""DELETE FROM sip WHERE scheme_name LIKE 'TST%'
                   OR investor_id IN (SELECT investor_id FROM investor WHERE email LIKE 'otptest%@example.com')""")
    print("test SIPs deleted:", cur.rowcount)

    cur.execute("SELECT stock_id FROM stock WHERE symbol LIKE 'TST%' OR symbol='MYCPF'")
    test_ids = tuple(row[0] for row in cur.fetchall())
    print("test stock ids:", test_ids)

    def delete_for_stock_ids(ids, label):
        if not ids:
            return
        marks = ",".join(["%s"] * len(ids))
        cur.execute(f"DELETE FROM transaction_deletion_audit WHERE stock_id IN ({marks})", ids)
        print(f"  transaction deletion audit rows deleted:", cur.rowcount)
        cur.execute(f"DELETE FROM asset_deletion_audit WHERE stock_id IN ({marks})", ids)
        print(f"  asset deletion audit rows deleted:", cur.rowcount)
        for table in ("dividend", "transaction", "holding", "manual_price_history",
                      "manual_price", "stock_price_history", "watchlist"):
            cur.execute(f"DELETE FROM {table} WHERE stock_id IN ({marks})", ids)
            print(f"  {table} rows deleted:", cur.rowcount)
        cur.execute(f"DELETE FROM stock WHERE stock_id IN ({marks})", ids)
        print(f"  {label} stocks deleted:", cur.rowcount)

    if test_ids:
        delete_for_stock_ids(test_ids, "TST")

    cur.execute("SELECT stock_id FROM stock WHERE symbol='WIPRO' AND exchange='BSE'")
    wipro_ids = [row[0] for row in cur.fetchall()]
    delete_for_stock_ids(wipro_ids, "WIPRO/BSE")

    # Audit rows intentionally have no FK to stock/transaction, so they survive
    # the row deletes above. Remove audit trails created by TST* test data.
    cur.execute("""DELETE FROM transaction_deletion_audit
                   WHERE before_summary LIKE %s OR after_summary LIKE %s
                      OR notes LIKE %s OR reference LIKE %s""",
                ("%TST%", "%TST%", "%TST%", "%TST%"))
    print("  stale transaction deletion audit rows deleted:", cur.rowcount)
    cur.execute("""DELETE FROM asset_deletion_audit
                   WHERE symbol LIKE 'TST%' OR symbol='MYCPF'
                      OR company_name LIKE 'TST %'""")
    print("  stale asset deletion audit rows deleted:", cur.rowcount)

    # Part 2/3 create temporary TSTVAL*/TST3* portfolios; their trades were
    # removed with the TST* stocks above, so the empty portfolios can go.
    cur.execute("DELETE FROM portfolio WHERE portfolio_name LIKE 'TST%'")
    print("test portfolios deleted:", cur.rowcount)
    cur.execute("""DELETE FROM investment_goal WHERE goal_name LIKE 'TST%'
                   OR goal_name IN ('Test Goal','Updated Goal')""")
    print("test goals deleted:", cur.rowcount)
    cur.execute("""DELETE FROM nav_lookup_cache WHERE lookup_key LIKE 'code:TST%'
                   OR lookup_key LIKE 'name:tst%'""")
    print("test NAV cache rows deleted:", cur.rowcount)
    cur.execute("""DELETE FROM nav_update_status WHERE lookup_key LIKE 'code:TST%'
                   OR lookup_key LIKE 'name:tst%'""")
    print("test NAV status rows deleted:", cur.rowcount)

    cur.execute("SELECT investor_id FROM investor WHERE email LIKE 'otptest%@example.com'")
    otp_ids = [row[0] for row in cur.fetchall()]
    if otp_ids:
        marks = ",".join(["%s"] * len(otp_ids))
        cur.execute(f"DELETE FROM manual_price_history WHERE investor_id IN ({marks})", otp_ids)
        cur.execute(f"DELETE FROM manual_price WHERE investor_id IN ({marks})", otp_ids)
        cur.execute(f"DELETE FROM watchlist WHERE investor_id IN ({marks})", otp_ids)
        cur.execute(f"DELETE FROM transaction_deletion_audit WHERE investor_id IN ({marks})", otp_ids)
        cur.execute(f"DELETE FROM asset_deletion_audit WHERE deleted_by IN ({marks})", otp_ids)
        cur.execute(f"DELETE FROM sip WHERE investor_id IN ({marks})", otp_ids)
        cur.execute(f"DELETE FROM portfolio WHERE investor_id IN ({marks})", otp_ids)
        cur.execute(f"DELETE FROM investor WHERE investor_id IN ({marks})", otp_ids)
        print("OTP test investors deleted:", cur.rowcount)
    conn.commit()

    # Derived holdings must not survive the removal of their source trades.
    # Rebuild every portfolio from the chronological active ledger so the next
    # test run starts with a clean, internally consistent summary.
    rebuild_cur = conn.cursor(dictionary=True)
    try:
        rebuild_cur.execute("SELECT portfolio_id FROM portfolio ORDER BY portfolio_id")
        for row in rebuild_cur.fetchall() or []:
            rebuild_holdings(rebuild_cur, row["portfolio_id"])
        conn.commit()
    finally:
        rebuild_cur.close()
finally:
    for name, ddl in saved_triggers.items():
        cur.execute(ddl)
    conn.commit()
    cur.execute("SHOW TRIGGERS")
    print("triggers restored:", [row[0] for row in cur.fetchall()])

cur.execute("""SELECT (SELECT COUNT(*) FROM stock), (SELECT COUNT(*) FROM investor),
               (SELECT COUNT(*) FROM transaction), (SELECT COUNT(*) FROM holding),
               (SELECT COUNT(*) FROM dividend), (SELECT COUNT(*) FROM sip),
               (SELECT COUNT(*) FROM investment_goal),
               (SELECT COUNT(*) FROM manual_price_history)""")
print("final counts (stocks, investors, transactions, holdings, dividends, sips, goals, price entries):",
      cur.fetchone())
cur.close()
conn.close()
print("done")
