import time

import mysql.connector
from mysql.connector import pooling
from mysql.connector.errors import PoolError
from config import Config

_pool = None

def get_pool():
    global _pool
    if _pool is None:
        # The dashboard fires several independent requests at once. Five
        # connections were too few and produced transient 500s; a larger pool
        # plus a short retry keeps the UI stable without inventing any data.
        _pool = pooling.MySQLConnectionPool(
            pool_name="investiq_pool",
            pool_size=20,
            host=Config.DB_HOST,
            port=Config.DB_PORT,
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            database=Config.DB_NAME,
            autocommit=False,
        )
    return _pool

def get_db():
    """Borrow a connection, waiting briefly if every pooled connection is busy."""
    delay = 0.02
    for attempt in range(25):
        try:
            return get_pool().get_connection()
        except PoolError:
            if attempt == 24:
                raise
            time.sleep(delay)
            delay = min(delay * 1.4, 0.25)

def connect_raw():
    """Direct connection for migration/import scripts that own their transaction."""
    return mysql.connector.connect(
        host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
        password=Config.DB_PASSWORD, database=Config.DB_NAME)


def query(sql, params=None, fetchone=False, fetchall=True, commit=False):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params or ())
        if commit:
            conn.commit()
        if fetchone:
            return cur.fetchone()
        if fetchall and cur.description:
            return cur.fetchall()
        return None
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
