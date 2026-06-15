from fastapi import APIRouter, Depends
from backend.database import get_connection
from backend.auth import verify_token

router = APIRouter(prefix="/intersecciones", tags=["intersecciones"])

@router.get("/")
def get_intersecciones(email=Depends(verify_token)):
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM intersecciones ORDER BY id")
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data

@router.get("/{id}/ultima-decision")
def get_ultima_decision(id: int, email=Depends(verify_token)):
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT
            d.id,
            fv.nombre AS fase_verde,
            fr.nombre AS fase_rojo,
            d.tiempo_verde_seg,
            d.tiempo_rojo_seg,
            d.conteo_avenida,
            d.conteo_calle,
            d.timestamp
        FROM decisiones d
        JOIN fases fv ON d.fase_verde_id = fv.id
        JOIN fases fr ON d.fase_rojo_id  = fr.id
        WHERE d.interseccion_id = %s
        ORDER BY d.timestamp DESC
        LIMIT 1
    """, (id,))
    data = cursor.fetchone()
    cursor.close()
    conn.close()
    return data