from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from backend.database import get_connection
from backend.auth import verify_password, create_token, hash_password
from backend.routers import intersecciones, decisiones, invasiones, control, usuarios

app = FastAPI(title="Sistema Semafórico Inteligente - Av. Camacho")

# ─── CORS ─────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── ROUTERS ──────────────────────────────────────────────────────────────────
app.include_router(intersecciones.router)
app.include_router(decisiones.router)
app.include_router(invasiones.router)
app.include_router(control.router)
app.include_router(usuarios.router)

# ─── LOGIN ────────────────────────────────────────────────────────────────────
@app.post("/auth/login")
def login(form: OAuth2PasswordRequestForm = Depends()):
    conn   = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM usuarios WHERE email = %s AND activo = TRUE",
        (form.username,)
    )
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    if not user:
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")
    if not verify_password(form.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    token = create_token({
        "sub":    user["email"],
        "nombre": user["nombre"],
        "rol":    user["rol"],
    })
    return {
        "access_token": token,
        "token_type":   "bearer",
        "nombre":       user["nombre"],
        "email":        user["email"],
        "rol":          user["rol"],
    }

# ─── HEALTH CHECK ─────────────────────────────────────────────────────────────
@app.get("/")
def root():
    return {"status": "ok", "sistema": "Semaforo Inteligente Av. Camacho"}
