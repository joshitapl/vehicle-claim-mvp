"""
Thin MySQL data-access layer. All queries are parameterized to prevent
SQL injection. A small connection pool keeps this simple but production-safe.
"""
import mysql.connector
from mysql.connector import pooling
from config import Config

_pool = None


def init_pool():
    global _pool
    if _pool is None:
        _pool = pooling.MySQLConnectionPool(
            pool_name="claims_pool",
            pool_size=5,
            host=Config.DB_HOST,
            port=Config.DB_PORT,
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            database=Config.DB_NAME,
            autocommit=False,
        )
    return _pool


def get_conn():
    return init_pool().get_connection()


def execute(query, params=None, fetch=None, commit=False):
    """
    fetch: None | 'one' | 'all'
    Returns lastrowid when commit=True and no fetch requested (for INSERTs).
    """
    conn = get_conn()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(query, params or ())
        result = None
        if fetch == "one":
            result = cur.fetchone()
        elif fetch == "all":
            result = cur.fetchall()
        if commit:
            conn.commit()
            if result is None:
                result = cur.lastrowid
        cur.close()
        return result
    except mysql.connector.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def executemany(query, param_list, commit=True):
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.executemany(query, param_list)
        if commit:
            conn.commit()
        cur.close()
    except mysql.connector.Error:
        conn.rollback()
        raise
    finally:
        conn.close()
