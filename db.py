import os
import queue
import threading
import time
import pymysql
from dotenv import load_dotenv
from flask import g, has_app_context

load_dotenv()

_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", 2))
_PING_INTERVAL = float(os.getenv("DB_PING_INTERVAL", 20))
_CACHE_DEFAULT_TTL = int(os.getenv("DB_CACHE_TTL", 60))

_pool = queue.Queue(maxsize=_POOL_SIZE)
_DISCONNECT_CODES = (2006, 2013, 2055)

_cache = {}
_cache_version = 0
_cache_lock = threading.Lock()


def invalidate_cache():
    """Vide le cache mémoire après toute écriture SQL validée."""
    global _cache_version
    with _cache_lock:
        _cache.clear()
        _cache_version += 1


def _create_connection():
    """Ouvre une nouvelle connexion MySQL en mode autocommit."""
    return pymysql.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
        read_timeout=15,
        write_timeout=15,
        autocommit=True,
    )


def _close_quietly(conn):
    if conn is None:
        return
    try:
        conn.close()
    except Exception:
        pass


def _is_disconnect_error(exc, codes=_DISCONNECT_CODES):
    if isinstance(exc, pymysql.err.InterfaceError):
        return True
    if isinstance(exc, pymysql.err.OperationalError) and exc.args:
        return exc.args[0] in codes
    return False


def _borrow_connection():
    """Récupère une connexion du pool sans ping si elle est récente."""
    while True:
        try:
            conn, last_used = _pool.get_nowait()
        except queue.Empty:
            return _create_connection()
        if (time.monotonic() - last_used) < _PING_INTERVAL:
            return conn
        try:
            conn.ping(reconnect=True)
            return conn
        except Exception:
            _close_quietly(conn)


def _release_connection(conn):
    """Replace la connexion saine dans le pool avec son horodatage."""
    if conn is None or not getattr(conn, "open", False):
        _close_quietly(conn)
        return
    try:
        _pool.put_nowait((conn, time.monotonic()))
    except queue.Full:
        _close_quietly(conn)


def get_request_connection():
    """Retourne la connexion unique partagée pendant toute la requête HTTP."""
    if not has_app_context():
        return _borrow_connection()
    if "db_conn" not in g:
        g.db_conn = _borrow_connection()
    return g.db_conn


def close_request_connection(exception=None):
    """Libère la connexion à la fin de la requête HTTP."""
    conn = g.pop("db_conn", None)
    if conn is None:
        return
    if exception is not None:
        try:
            conn.rollback()
        except Exception:
            _close_quietly(conn)
            return
    _release_connection(conn)


def init_app(app):
    """Enregistre la libération automatique des connexions auprès de Flask."""
    app.teardown_appcontext(close_request_connection)


def get_connection():
    """Ouvre une connexion dédiée (hors pool)."""
    return _create_connection()


class transaction:
    """Exécute plusieurs requêtes SQL dans une transaction ACID unique."""

    def __enter__(self):
        self._managed = has_app_context()
        self.conn = get_request_connection() if self._managed else _borrow_connection()
        try:
            self.conn.begin()
        except (pymysql.err.OperationalError, pymysql.err.InterfaceError):
            _close_quietly(self.conn)
            self.conn = _create_connection()
            if self._managed:
                g.db_conn = self.conn
            self.conn.begin()
        self.cur = self.conn.cursor()
        return self.cur

    def __exit__(self, exc_type, exc_val, exc_tb):
        broken = False
        try:
            if exc_type is None:
                self.conn.commit()
                invalidate_cache()
            else:
                try:
                    self.conn.rollback()
                except Exception:
                    broken = True
        except Exception:
            broken = True
            raise
        finally:
            try:
                self.cur.close()
            except Exception:
                pass
            if broken:
                _close_quietly(self.conn)
                if self._managed:
                    g.pop("db_conn", None)
            elif not self._managed:
                _release_connection(self.conn)
        return False


def _execute_op(sql, params, fetch, retry_codes):
    for attempt in range(2):
        managed = has_app_context()
        conn = get_request_connection() if managed else _borrow_connection()
        broken = False
        try:
            with conn.cursor() as cur:
                if params:
                    cur.execute(sql, params)
                else:
                    cur.execute(sql)
                if fetch:
                    return cur.fetchall()
                invalidate_cache()
                return cur.lastrowid
        except (pymysql.err.OperationalError, pymysql.err.InterfaceError) as exc:
            if _is_disconnect_error(exc, retry_codes):
                broken = True
                _close_quietly(conn)
                if managed:
                    g.pop("db_conn", None)
                if attempt == 0:
                    continue
            raise
        finally:
            if not managed and not broken:
                _release_connection(conn)


def query(sql, params=None):
    """Exécute un SELECT en direct sur MySQL et renvoie des dictionnaires."""
    return _execute_op(sql, params, fetch=True, retry_codes=(2006, 2013, 2055))


def cached_query(sql, params=None, ttl=None):
    """Exécute un SELECT avec mise en cache mémoire de courte durée (en secondes)."""
    if ttl is None:
        ttl = _CACHE_DEFAULT_TTL
    if ttl <= 0:
        return query(sql, params)
    try:
        key = (sql, tuple(params) if params else ())
    except TypeError:
        return query(sql, params)

    now = time.monotonic()
    with _cache_lock:
        entry = _cache.get(key)
        if entry is not None and (now - entry[0]) < ttl:
            return entry[1]
        ver = _cache_version

    rows = query(sql, params)
    with _cache_lock:
        if _cache_version == ver:
            _cache[key] = (time.monotonic(), rows)
    return rows


def execute(sql, params=None):
    """Exécute un INSERT, UPDATE ou DELETE en autocommit et invalide le cache."""
    return _execute_op(sql, params, fetch=False, retry_codes=(2006, 2055))


def log_action(id_utilisateur, action, cible, description, cur=None):
    """Enregistre une trace dans historique_action."""
    sql = (
        "INSERT INTO historique_action (id_utilisateur, action, cible, description) "
        "VALUES (%s, %s, %s, %s)"
    )
    vals = (id_utilisateur, action[:60], (cible or "")[:120], description[:255])
    if cur is not None:
        cur.execute(sql, vals)
    else:
        execute(sql, vals)