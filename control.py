from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from backend.database import get_connection
from backend.auth import verify_token

router = APIRouter(prefix="/control", tags=["control"])

# ─── MODELOS ──────────────────────────────────────────────────────────────────

class CambioModo(BaseModel):
    modo: str  # ADAPTATIVO | FIJO | AVENIDA_VERDE

class TiempoFijo(BaseModel):
    tiempo_verde:    int
    tiempo_rojo:     int
    tiempo_amarillo: int = 2

# ─── HELPERS ──────────────────────────────────────────────────────────────────

def get_usuario(email):
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT rol FROM usuarios WHERE email = %s AND activo = TRUE", (email,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()
    return user

def require_operario(email=Depends(verify_token)):
    """Permite operario y administrador no (admin es solo gestion de usuarios)"""
    user = get_usuario(email)
    if not user or user["rol"] not in ["operario"]:
        raise HTTPException(status_code=403, detail="Se requiere rol operario")
    return email

def require_any(email=Depends(verify_token)):
    """Permite cualquier rol autenticado y activo"""
    user = get_usuario(email)
    if not user:
        raise HTTPException(status_code=403, detail="Usuario no encontrado o inactivo")
    return email

def get_modo_actual(cursor):
    cursor.execute("""
        SELECT modo FROM modos_operacion
        WHERE activo = TRUE
        ORDER BY timestamp DESC
        LIMIT 1
    """)
    row = cursor.fetchone()
    return row["modo"] if row else "ADAPTATIVO"

# ─── ENDPOINTS MODO ───────────────────────────────────────────────────────────

@router.get("/modo")
def get_modo(email=Depends(require_any)):
    """Obtiene el modo actual — cualquier usuario autenticado"""
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT modo, timestamp, activado_por
        FROM modos_operacion
        WHERE activo = TRUE
        ORDER BY timestamp DESC
        LIMIT 1
    """)
    data = cursor.fetchone()
    cursor.close()
    conn.close()
    return data or {"modo": "ADAPTATIVO", "timestamp": None, "activado_por": "sistema"}


@router.post("/modo")
def cambiar_modo(body: CambioModo, email=Depends(require_operario)):
    """Cambia el modo de operación — solo operario"""
    modos_validos = ["ADAPTATIVO", "FIJO", "AVENIDA_VERDE"]
    if body.modo not in modos_validos:
        raise HTTPException(status_code=400, detail=f"Modo inválido. Usa: {modos_validos}")

    conn   = get_connection()
    cursor = conn.cursor()

    modo_anterior = get_modo_actual(cursor)

    if modo_anterior == body.modo:
        cursor.close()
        conn.close()
        return {"mensaje": f"El sistema ya está en modo {body.modo}"}

    # Desactivar modo actual
    cursor.execute("UPDATE modos_operacion SET activo = FALSE WHERE activo = TRUE")

    # Activar nuevo modo
    cursor.execute("""
        INSERT INTO modos_operacion (modo, activo, activado_por)
        VALUES (%s, TRUE, %s)
    """, (body.modo, email))

    # Guardar historial
    cursor.execute("""
        INSERT INTO historial_modos (modo_anterior, modo_nuevo, cambiado_por)
        VALUES (%s, %s, %s)
    """, (modo_anterior, body.modo, email))

    conn.commit()
    cursor.close()
    conn.close()

    return {
        "mensaje":       f"Modo cambiado a {body.modo}",
        "modo_anterior": modo_anterior,
        "modo_nuevo":    body.modo,
        "cambiado_por":  email,
    }


@router.get("/historial-modos")
def get_historial_modos(limit: int = 50, email=Depends(require_any)):
    """Historial de cambios de modo — cualquier usuario autenticado"""
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, modo_anterior, modo_nuevo, cambiado_por, timestamp
        FROM historial_modos
        ORDER BY timestamp DESC
        LIMIT %s
    """, (limit,))
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data


# ─── ENDPOINTS TIEMPOS FIJOS ──────────────────────────────────────────────────

@router.get("/tiempos-fijos")
def get_tiempos_fijos(email=Depends(require_any)):
    """Obtiene tiempos fijos de todas las intersecciones — cualquier usuario"""
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT
            tf.id,
            tf.interseccion_id,
            i.nombre        AS interseccion,
            tf.tiempo_verde,
            tf.tiempo_rojo,
            tf.tiempo_amarillo,
            tf.actualizado_por,
            tf.actualizado_at
        FROM tiempos_fijos tf
        JOIN intersecciones i ON tf.interseccion_id = i.id
        ORDER BY tf.interseccion_id
    """)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data


@router.put("/tiempos-fijos/{interseccion_id}")
def actualizar_tiempos_fijos(
    interseccion_id: int,
    body: TiempoFijo,
    email=Depends(require_operario)
):
    """Actualiza tiempos fijos de una intersección — solo operario"""
    if body.tiempo_verde < 5 or body.tiempo_verde > 120:
        raise HTTPException(status_code=400, detail="Tiempo verde debe estar entre 5 y 120 segundos")
    if body.tiempo_rojo < 5 or body.tiempo_rojo > 120:
        raise HTTPException(status_code=400, detail="Tiempo rojo debe estar entre 5 y 120 segundos")

    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE tiempos_fijos
        SET tiempo_verde    = %s,
            tiempo_rojo     = %s,
            tiempo_amarillo = %s,
            actualizado_por = %s,
            actualizado_at  = CURRENT_TIMESTAMP
        WHERE interseccion_id = %s
    """, (body.tiempo_verde, body.tiempo_rojo, body.tiempo_amarillo, email, interseccion_id))
    conn.commit()
    cursor.close()
    conn.close()
    return {"mensaje": f"Tiempos actualizados para intersección {interseccion_id}"}
