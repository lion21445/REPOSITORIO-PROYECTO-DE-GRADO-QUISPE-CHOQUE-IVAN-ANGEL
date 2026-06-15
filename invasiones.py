from fastapi import APIRouter, Depends
from backend.database import get_connection
from backend.auth import verify_token
from typing import Optional

router = APIRouter(prefix="/invasiones", tags=["invasiones"])

@router.get("/")
def get_invasiones(
    interseccion_id: Optional[int] = None,
    fecha:           Optional[str] = None,
    limit:           int           = 50,
    email=Depends(verify_token)
):
    conn   = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT
            inv.id,
            i.nombre   AS interseccion,
            pp.nombre  AS paso_peatonal,
            f.nombre   AS fase_activa,
            inv.timestamp
        FROM invasiones_peatonales inv
        JOIN intersecciones   i  ON inv.interseccion_id  = i.id
        JOIN pasos_peatonales pp ON inv.paso_peatonal_id = pp.id
        JOIN fases            f  ON inv.fase_activa_id   = f.id
        WHERE 1=1
    """
    params = []

    if interseccion_id:
        query += " AND inv.interseccion_id = %s"
        params.append(interseccion_id)

    if fecha:
        query += " AND DATE(inv.timestamp) = %s"
        params.append(fecha)

    query += " ORDER BY inv.timestamp DESC LIMIT %s"
    params.append(limit)

    cursor.execute(query, params)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data

@router.get("/por-hora")
def get_invasiones_por_hora(
    interseccion_id: Optional[int] = None,
    fecha:           Optional[str] = None,
    email=Depends(verify_token)
):
    conn   = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT
            EXTRACT(HOUR FROM inv.timestamp) AS hora,
            COUNT(*) AS total
        FROM invasiones_peatonales inv
        WHERE 1=1
    """
    params = []

    if interseccion_id:
        query += " AND inv.interseccion_id = %s"
        params.append(interseccion_id)

    if fecha:
        query += " AND DATE(inv.timestamp) = %s"
        params.append(fecha)

    query += " GROUP BY hora ORDER BY hora"

    cursor.execute(query, params)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data