import psycopg2
from psycopg2.extras import RealDictCursor

DB_CONFIG = {
    "host":     "127.0.0.1",
    "port":     5432,
    "user":     "postgres",
    "password": "21445",
    "database": "semaforo_db"
}

def get_connection():
    return psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)