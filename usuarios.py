from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from backend.database import get_connection
from backend.auth import verify_token, hash_password

router = APIRouter(prefix="/usuarios", tags=["usuarios"])

# ─── MODELOS ──────────────────────────────────────────────────────────────────

class CrearUsuario(BaseModel):
    nombre:   str
    email:    str
    password: str
    rol:      str  # operario | supervisor

class ActualizarUsuario(BaseModel):
    nombre: Optional[str]  = None
    rol:    Optional[str]  = None
    activo: Optional[bool] = None

# ─── HELPER ───────────────────────────────────────────────────────────────────

def require_admin(email=Depends(verify_token)):
    """Solo administrador puede gestionar usuarios"""
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT rol FROM usuarios WHERE email = %s AND activo = TRUE", (email,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()
    if not user or user["rol"] != "administrador":
        raise HTTPException(status_code=403, detail="Se requiere rol administrador")
    return email

# ─── ENDPOINTS ────────────────────────────────────────────────────────────────

@router.get("/yo")
def get_mi_perfil(email=Depends(verify_token)):
    """Perfil del usuario autenticado — cualquier rol"""
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, nombre, email, rol, activo, created_at
        FROM usuarios WHERE email = %s
    """, (email,))
    data = cursor.fetchone()
    cursor.close()
    conn.close()
    return data


@router.get("/")
def get_usuarios(email=Depends(require_admin)):
    """Lista todos los usuarios — solo administrador"""
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, nombre, email, rol, activo, created_at
        FROM usuarios
        ORDER BY created_at DESC
    """)
    data = cursor.fetchall()
    cursor.close()
    conn.close()
    return data


@router.post("/")
def crear_usuario(body: CrearUsuario, email=Depends(require_admin)):
    """Crea un nuevo usuario — solo administrador"""
    # Administrador solo puede crear operarios y supervisores
    roles_validos = ["operario", "supervisor"]
    if body.rol not in roles_validos:
        raise HTTPException(
            status_code=400,
            detail=f"Solo puedes crear usuarios con rol: {roles_validos}"
        )

    conn   = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM usuarios WHERE email = %s", (body.email,))
    if cursor.fetchone():
        cursor.close()
        conn.close()
        raise HTTPException(status_code=400, detail="El email ya está registrado")

    password_hash = hash_password(body.password)
    cursor.execute("""
        INSERT INTO usuarios (nombre, email, password_hash, rol, activo)
        VALUES (%s, %s, %s, %s, TRUE)
        RETURNING id, nombre, email, rol, activo, created_at
    """, (body.nombre, body.email, password_hash, body.rol))

    nuevo = cursor.fetchone()
    conn.commit()
    cursor.close()
    conn.close()
    return nuevo


@router.put("/{usuario_id}")
def actualizar_usuario(
    usuario_id: int,
    body: ActualizarUsuario,
    email=Depends(require_admin)
):
    """Actualiza rol o estado de un usuario — solo administrador"""
    conn   = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM usuarios WHERE id = %s", (usuario_id,))
    user = cursor.fetchone()
    if not user:
        cursor.close()
        conn.close()
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    # No puede desactivarse a sí mismo
    if body.activo == False and user["email"] == email:
        cursor.close()
        conn.close()
        raise HTTPException(status_code=400, detail="No puedes desactivarte a ti mismo")

    # No puede cambiar el rol de otro administrador
    if body.rol and user["rol"] == "administrador":
        cursor.close()
        conn.close()
        raise HTTPException(status_code=400, detail="No puedes modificar el rol de otro administrador")

    # Solo puede asignar roles operario y supervisor
    if body.rol and body.rol not in ["operario", "supervisor"]:
        cursor.close()
        conn.close()
        raise HTTPException(status_code=400, detail="Solo puedes asignar rol operario o supervisor")

    campos = []
    params = []
    if body.nombre is not None:
        campos.append("nombre = %s")
        params.append(body.nombre)
    if body.rol is not None:
        campos.append("rol = %s")
        params.append(body.rol)
    if body.activo is not None:
        campos.append("activo = %s")
        params.append(body.activo)

    if not campos:
        raise HTTPException(status_code=400, detail="No hay campos para actualizar")

    params.append(usuario_id)
    cursor.execute(f"""
        UPDATE usuarios SET {', '.join(campos)}
        WHERE id = %s
        RETURNING id, nombre, email, rol, activo
    """, params)

    actualizado = cursor.fetchone()
    conn.commit()
    cursor.close()
    conn.close()
    return actualizado
