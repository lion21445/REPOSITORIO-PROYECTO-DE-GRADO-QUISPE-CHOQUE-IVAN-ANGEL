-- ================================================================
-- BASE DE DATOS: semaforo_db
-- Sistema de Control Inteligente de Intersecciones Semaforizadas
-- Av. Eliodoro Camacho — La Paz, Bolivia
-- PostgreSQL
-- ================================================================

-- ─── TABLAS PRINCIPALES ──────────────────────────────────────────

-- Intersecciones semaforizadas del sistema
CREATE TABLE intersecciones (
    id                SERIAL PRIMARY KEY,
    nombre            VARCHAR(100) NOT NULL,
    calle_transversal VARCHAR(100) NOT NULL,
    ubicacion         VARCHAR(200)
);

-- Fases semafóricas (2 por intersección: FASE_AVENIDA y FASE_CALLE)
CREATE TABLE fases (
    id              SERIAL PRIMARY KEY,
    interseccion_id INT NOT NULL REFERENCES intersecciones(id),
    nombre          VARCHAR(50)  NOT NULL,
    descripcion     VARCHAR(200)
);

-- Pasos peatonales (3 por intersección)
-- fase_vigilancia_id indica en qué fase se vigila ese paso (cuando está en rojo)
CREATE TABLE pasos_peatonales (
    id                 SERIAL PRIMARY KEY,
    interseccion_id    INT NOT NULL REFERENCES intersecciones(id),
    nombre             VARCHAR(100) NOT NULL,
    fase_vigilancia_id INT NOT NULL REFERENCES fases(id)
);

-- Decisiones del algoritmo semafórico adaptativo
CREATE TABLE decisiones (
    id               SERIAL PRIMARY KEY,
    interseccion_id  INT NOT NULL REFERENCES intersecciones(id),
    fase_verde_id    INT NOT NULL REFERENCES fases(id),
    fase_rojo_id     INT NOT NULL REFERENCES fases(id),
    tiempo_verde_seg INT NOT NULL,
    tiempo_rojo_seg  INT NOT NULL,
    conteo_avenida   INT NOT NULL,
    conteo_calle     INT NOT NULL,
    timestamp        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Registro de invasiones de paso peatonal detectadas
CREATE TABLE invasiones_peatonales (
    id               SERIAL PRIMARY KEY,
    interseccion_id  INT NOT NULL REFERENCES intersecciones(id),
    paso_peatonal_id INT NOT NULL REFERENCES pasos_peatonales(id),
    fase_activa_id   INT NOT NULL REFERENCES fases(id),
    timestamp        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ─── CONTROL Y MODOS ─────────────────────────────────────────────

-- Modos de operación del sistema (ADAPTATIVO, FIJO, AVENIDA_VERDE)
CREATE TABLE modos_operacion (
    id           SERIAL PRIMARY KEY,
    modo         VARCHAR(20) NOT NULL
                 CHECK (modo IN ('ADAPTATIVO', 'FIJO', 'AVENIDA_VERDE')),
    activo       BOOLEAN     DEFAULT TRUE,
    activado_por VARCHAR(100) NOT NULL,
    timestamp    TIMESTAMP   DEFAULT CURRENT_TIMESTAMP
);

-- Tiempos fijos configurables por intersección (modo FIJO)
CREATE TABLE tiempos_fijos (
    id              SERIAL PRIMARY KEY,
    interseccion_id INT NOT NULL REFERENCES intersecciones(id),
    tiempo_verde    INT NOT NULL DEFAULT 30,
    tiempo_rojo     INT NOT NULL DEFAULT 34,
    tiempo_amarillo INT NOT NULL DEFAULT 2,
    actualizado_por VARCHAR(100),
    actualizado_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(interseccion_id)
);

-- Historial de cambios de modo (auditoría)
CREATE TABLE historial_modos (
    id            SERIAL PRIMARY KEY,
    modo_anterior VARCHAR(20),
    modo_nuevo    VARCHAR(20)  NOT NULL,
    cambiado_por  VARCHAR(100) NOT NULL,
    timestamp     TIMESTAMP    DEFAULT CURRENT_TIMESTAMP
);

-- ─── USUARIOS Y ROLES ────────────────────────────────────────────

-- Usuarios del sistema con control de acceso por roles
CREATE TABLE usuarios (
    id            SERIAL PRIMARY KEY,
    nombre        VARCHAR(100) NOT NULL,
    email         VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    rol           VARCHAR(20)  NOT NULL DEFAULT 'supervisor'
                  CHECK (rol IN ('administrador', 'operario', 'supervisor')),
    activo        BOOLEAN   DEFAULT TRUE,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ================================================================
-- DATOS INICIALES
-- ================================================================

-- ─── INTERSECCIONES ──────────────────────────────────────────────

INSERT INTO intersecciones (nombre, calle_transversal, ubicacion) VALUES
('Av. Camacho - Calle Bueno',    'Calle Bueno',    'Av. Camacho cuadra 1, La Paz'),
('Av. Camacho - Calle Loayza',   'Calle Loayza',   'Av. Camacho cuadra 2, La Paz'),
('Av. Camacho - Calle C.Colon',  'Calle C.Colon',  'Av. Camacho cuadra 3, La Paz'),
('Av. Camacho - Calle Ayacucho', 'Calle Ayacucho', 'Av. Camacho cuadra 4, La Paz');

-- ─── FASES (2 por intersección = 8 total) ────────────────────────

INSERT INTO fases (interseccion_id, nombre, descripcion) VALUES
(1, 'FASE_AVENIDA', 'Av. Camacho subida y bajada en verde'),
(1, 'FASE_CALLE',   'Calle Bueno en verde'),
(2, 'FASE_AVENIDA', 'Av. Camacho subida y bajada en verde'),
(2, 'FASE_CALLE',   'Calle Loayza en verde'),
(3, 'FASE_AVENIDA', 'Av. Camacho subida y bajada en verde'),
(3, 'FASE_CALLE',   'Calle C.Colon en verde'),
(4, 'FASE_AVENIDA', 'Av. Camacho subida y bajada en verde'),
(4, 'FASE_CALLE',   'Calle Ayacucho en verde');

-- ─── PASOS PEATONALES (3 por intersección = 12 total) ────────────
-- fase_vigilancia_id apunta a la fase en la que ese paso está en ROJO
-- Es decir: se vigila cuando la fase opuesta está en verde

INSERT INTO pasos_peatonales (interseccion_id, nombre, fase_vigilancia_id) VALUES
-- Intersección 1: Calle Bueno
(1, 'Paso Av. Camacho Subida', 2),  -- vigilar cuando FASE_CALLE verde (avenida rojo)
(1, 'Paso Av. Camacho Bajada', 2),
(1, 'Paso Calle Bueno',        1),  -- vigilar cuando FASE_AVENIDA verde (calle rojo)
-- Intersección 2: Calle Loayza
(2, 'Paso Av. Camacho Subida', 4),
(2, 'Paso Av. Camacho Bajada', 4),
(2, 'Paso Calle Loayza',       3),
-- Intersección 3: Calle Colón
(3, 'Paso Av. Camacho Subida', 6),
(3, 'Paso Av. Camacho Bajada', 6),
(3, 'Paso Calle C.Colon',      5),
-- Intersección 4: Calle Ayacucho
(4, 'Paso Av. Camacho Subida', 8),
(4, 'Paso Av. Camacho Bajada', 8),
(4, 'Paso Calle Ayacucho',     7);

-- ─── TIEMPOS FIJOS DEFAULT ───────────────────────────────────────
-- Valores iniciales según normativa municipal: 30s verde / 34s rojo / 2s amarillo

INSERT INTO tiempos_fijos
    (interseccion_id, tiempo_verde, tiempo_rojo, tiempo_amarillo, actualizado_por)
VALUES
    (1, 30, 34, 2, 'sistema'),
    (2, 30, 34, 2, 'sistema'),
    (3, 30, 34, 2, 'sistema'),
    (4, 30, 34, 2, 'sistema');

-- ─── MODO INICIAL ────────────────────────────────────────────────

INSERT INTO modos_operacion (modo, activo, activado_por)
VALUES ('ADAPTATIVO', TRUE, 'sistema');

-- ─── USUARIO ADMINISTRADOR INICIAL ───────────────────────────────
-- Contraseña hasheada con bcrypt (python: passlib CryptContext)

INSERT INTO usuarios (nombre, email, password_hash, rol, activo)
VALUES (
    'Administrador',
    'ivan@semaforo.bo',
    '$2b$12$/EPpCP0cLFu22VIwtt6nbeZj8.WfkG6.iegh3ZZToHh90AlI5X2MO',
    'administrador',
    TRUE
);
