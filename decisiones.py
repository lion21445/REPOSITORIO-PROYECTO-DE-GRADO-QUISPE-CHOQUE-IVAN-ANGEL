from fastapi import APIRouter, Depends, Query
from backend.database import get_connection
from backend.auth import verify_token
from typing import Optional

router = APIRouter(prefix="/decisiones", tags=["decisiones"])

@router.get("/")
def get_decisiones(
    interseccion_id: Optional[int] = None,
    fecha:           Optional[str] = None,
    limit:           int           = 50,
    email=Depends(verify_token)
):
    conn   = get_connection()
    cursor = conn.cursor()

    query  = """
        SELECT
            d.id,
            i.nombre  AS interseccion,
            fv.nombre AS fase_verde,
            fr.nombre AS fase_rojo,
            d.tiempo_verde_seg,
            d.tiempo_rojo_seg,
            d.conteo_avenida,
            d.conteo_calle,
            d.timestamp
        FROM decisiones d
        JOIN intersecciones i ON d.interseccion_id = i.id
        JOIN fases fv         ON d.fase_verde_id   = fv.id
        JOIN fases fr         ON d.fase_rojo_id    = fr.id
        WHERE 1=1
    """
    params = []

    if interseccion_id:
        query += " AND d.interseccion_id = %s"
        params.append(interseccion_id)

    if fecha:
        query += " AND DATE(d.timestamp) = %s"
        params.append(fecha)

    query += " ORDER BY d.timestamp DESC LIMIT %s"
    params.append(limit)

    cursor.execute(query, params)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data

@router.get("/por-hora")
def get_decisiones_por_hora(
    interseccion_id: Optional[int] = None,
    fecha:           Optional[str] = None,
    email=Depends(verify_token)
):
    conn   = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT
            EXTRACT(HOUR FROM d.timestamp) AS hora,
            AVG(d.conteo_avenida + d.conteo_calle) AS promedio_autos,
            COUNT(*) AS total_decisiones
        FROM decisiones d
        WHERE 1=1
    """
    params = []

    if interseccion_id:
        query += " AND d.interseccion_id = %s"
        params.append(interseccion_id)

    if fecha:
        query += " AND DATE(d.timestamp) = %s"
        params.append(fecha)

    query += " GROUP BY hora ORDER BY hora"

    cursor.execute(query, params)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data

@router.get("/fases-resumen")
def get_fases_resumen(
    interseccion_id: Optional[int] = None,
    fecha:           Optional[str] = None,
    email=Depends(verify_token)
):
    conn   = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT
            fv.nombre AS fase,
            COUNT(*)  AS total
        FROM decisiones d
        JOIN fases fv ON d.fase_verde_id = fv.id
        WHERE 1=1
    """
    params = []

    if interseccion_id:
        query += " AND d.interseccion_id = %s"
        params.append(interseccion_id)

    if fecha:
        query += " AND DATE(d.timestamp) = %s"
        params.append(fecha)

    query += " GROUP BY fv.nombre"

    cursor.execute(query, params)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data