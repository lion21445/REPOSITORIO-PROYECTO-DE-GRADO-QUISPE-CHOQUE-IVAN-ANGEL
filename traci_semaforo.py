"""
Script TraCI — Sistema Semafórico Inteligente
Av. Eliodoro Camacho — La Paz, Bolivia
v4: conteo correcto (solo en fase ROJA) + normativa 10s mínimo
"""

import os, sys, time, json, random
import psycopg2, paho.mqtt.client as mqtt
from psycopg2.extras import RealDictCursor
from datetime import datetime

SUMO_HOME = r"C:\Program Files (x86)\Eclipse\Sumo"
if SUMO_HOME not in sys.path:
    sys.path.append(os.path.join(SUMO_HOME, "tools"))
import traci

PROJECT_DIR = r"C:\Users\IVAN\ProyectoSUMO"
CFG_FILE    = os.path.join(PROJECT_DIR, "camacho.sumocfg")
VIEW_FILE   = os.path.join(PROJECT_DIR, "camacho.view.xml")
SUMO_GUI    = os.path.join(SUMO_HOME, "bin", "sumo-gui.exe")
SUMO_BIN    = os.path.join(SUMO_HOME, "bin", "sumo.exe")
USE_GUI     = True

DB_CONFIG = {
    "host": "127.0.0.1", "port": 5432,
    "user": "postgres", "password": "21445",
    "database": "semaforo_db"
}

BROKER     = "broker.hivemq.com"
PORT       = 1883
BASE_TOPIC = "quispe_ivan/semaforo"

INTERSECCIONES = {
    1: {
        "nombre":        "Av. Camacho - Calle Bueno",
        "tls_id":        "cluster_11260285223_12877952064_12877958518_348025867_#1more",
        # Edges ENTRANTES avenida (donde autos esperan en ROJO) — para decisión
        "edges_avenida": ["-29263596#0", "-29263596#1", "1229897322"],
        # Edges ENTRANTES calle (donde autos esperan en ROJO) — para decisión
        "edges_calle":   ["602931753#0"],
        # Edges visualización = mismos que decisión (solo entrantes)
        "edges_avenida_viz": ["-29263596#0", "-29263596#1", "1229897322"],
        "edges_calle_viz":   ["602931753#0"],
        "pasos": {
            "FASE_AVENIDA": ["Paso Calle Bueno"],
            "FASE_CALLE":   ["Paso Av. Camacho Subida", "Paso Av. Camacho Bajada"],
        }
    },
    2: {
        "nombre":        "Av. Camacho - Calle Loayza",
        "tls_id":        "321691363",
        "edges_avenida": ["440060629", "-440060629"],
        "edges_calle":   ["44411414#1"],
        "edges_avenida_viz": ["440060629", "-440060629"],
        "edges_calle_viz":   ["44411414#1"],
        "pasos": {
            "FASE_AVENIDA": ["Paso Calle Loayza"],
            "FASE_CALLE":   ["Paso Av. Camacho Subida", "Paso Av. Camacho Bajada"],
        }
    },
    3: {
        "nombre":        "Av. Camacho - Calle C.Colon",
        "tls_id":        "321806597",
        "edges_avenida": ["440060631", "-440060631"],
        "edges_calle":   ["741967150#1"],
        "edges_avenida_viz": ["440060631", "-440060631"],
        "edges_calle_viz":   ["741967150#1"],
        "pasos": {
            "FASE_AVENIDA": ["Paso Calle C.Colon"],
            "FASE_CALLE":   ["Paso Av. Camacho Subida", "Paso Av. Camacho Bajada"],
        }
    },
    4: {
        "nombre":        "Av. Camacho - Calle Ayacucho",
        "tls_id":        "joinedS_cluster_11112637670_348025218_cluster_13613073790_13613248739_3313411956_414273702",
        "edges_avenida": ["440060633", "-440060633"],
        "edges_calle":   ["31279952#1"],
        "edges_avenida_viz": ["440060633", "-440060633"],
        "edges_calle_viz":   ["31279952#1"],
        "pasos": {
            "FASE_AVENIDA": ["Paso Calle Ayacucho"],
            "FASE_CALLE":   ["Paso Av. Camacho Subida", "Paso Av. Camacho Bajada"],
        }
    },
}

# ─── PARAMETROS ───────────────────────────────────────
TIEMPO_MINIMO   = 10   # normativa municipal — minimo garantizado
TIEMPO_MAXIMO   = 90
TIEMPO_AMARILLO = 2
PRIMER_CICLO    = 15   # primer ciclo corto para publicar pronto

# Estados del ciclo semafórico
VERDE_GANADOR   = "VERDE_GANADOR"
AMARILLO_TRANS1 = "AMARILLO_TRANS1"
VERDE_MINIMO    = "VERDE_MINIMO"
AMARILLO_TRANS2 = "AMARILLO_TRANS2"

THROTTLE_INVASION = 8
CHECK_MODO_CADA   = 100

# ─── DB ───────────────────────────────────────────────
def get_db():
    return psycopg2.connect(**DB_CONFIG, cursor_factory=RealDictCursor)

def get_modo_activo():
    try:
        conn = get_db(); cur = conn.cursor()
        cur.execute("SELECT modo FROM modos_operacion WHERE activo=TRUE ORDER BY timestamp DESC LIMIT 1")
        row = cur.fetchone(); cur.close(); conn.close()
        return row["modo"] if row else "ADAPTATIVO"
    except Exception as e:
        print(f"❌ Error modo: {e}"); return "ADAPTATIVO"

def get_tiempos_fijos(interseccion_id):
    try:
        conn = get_db(); cur = conn.cursor()
        cur.execute("SELECT tiempo_verde, tiempo_rojo, tiempo_amarillo FROM tiempos_fijos WHERE interseccion_id=%s", (interseccion_id,))
        row = cur.fetchone(); cur.close(); conn.close()
        return row if row else {"tiempo_verde": 30, "tiempo_rojo": 34, "tiempo_amarillo": 2}
    except:
        return {"tiempo_verde": 30, "tiempo_rojo": 34, "tiempo_amarillo": 2}

# ─── ALGORITMO ────────────────────────────────────────
def obtener_tiempo_max(total):
    if total <= 5:  return 30
    if total <= 15: return 60
    if total <= 30: return 75
    return 90

def algoritmo_semaforo(c_av, c_ca):
    """
    Algoritmo proporcional con factor de densidad.
    Usa conteos tomados durante la fase ROJA de cada dirección.
    Siempre garantiza TIEMPO_MINIMO para la fase perdedora (normativa).
    """
    total = c_av + c_ca
    if total == 0:
        return "FASE_AVENIDA", TIEMPO_MINIMO

    tmax = obtener_tiempo_max(total)

    if c_av >= c_ca:
        fase_ganador  = "FASE_AVENIDA"
        fase_perdedor = "FASE_CALLE"
        ganador       = c_av
    else:
        fase_ganador  = "FASE_CALLE"
        fase_perdedor = "FASE_AVENIDA"
        ganador       = c_ca

    ratio   = ganador / total
    t_verde = int(TIEMPO_MINIMO + ratio * (tmax - TIEMPO_MINIMO))
    t_verde = max(TIEMPO_MINIMO, min(t_verde, tmax))

    print(f"    📊 Algoritmo: Av={c_av} Ca={c_ca} Total={total} "
          f"Tef={tmax} ratio={ratio:.2f} → {fase_ganador} {t_verde}s")

    return fase_ganador, t_verde

# ─── TRACI HELPERS ────────────────────────────────────
def contar(edges):
    total = 0
    for e in edges:
        try: total += traci.edge.getLastStepVehicleNumber(e)
        except: pass
    return total

def aplicar_fase(tls_id, fase_verde, duracion_seg):
    try:
        logics = traci.trafficlight.getAllProgramLogics(tls_id)
        if not logics: return
        n   = len(logics[0].phases)
        idx = 0 if fase_verde == "FASE_AVENIDA" else (2 if n > 2 else 0)
        traci.trafficlight.setPhase(tls_id, idx)
        traci.trafficlight.setPhaseDuration(tls_id, int(duracion_seg * 1000))
    except Exception as e:
        print(f"⚠️ {tls_id[:25]}: {e}")

def avenida_verde_todos():
    for info in INTERSECCIONES.values():
        try:
            traci.trafficlight.setPhase(info["tls_id"], 0)
            traci.trafficlight.setPhaseDuration(info["tls_id"], 999999)
        except: pass

# ─── INVASIONES ───────────────────────────────────────
def detectar_invasion(info, fase_verde, ciclo, pct):
    """
    Solo detecta invasiones durante VERDE activo:
    - Si avenida está en verde → vigilar pasos de la calle (calle en rojo)
    - Si calle está en verde → vigilar pasos de la avenida (avenida en rojo)
    """
    if ciclo not in [VERDE_GANADOR, VERDE_MINIMO]: return []
    edges_rojo = info["edges_calle"] if fase_verde == "FASE_AVENIDA" else info["edges_avenida"]
    pasos      = info["pasos"].get(fase_verde, [])
    if not pasos: return []
    if contar(edges_rojo) > 0 and random.random() < pct/100:
        return [random.choice(pasos)]
    return []

# ─── MQTT ─────────────────────────────────────────────
def pub_decision(mc, iid, info, fv, tv, tr, cav, cca, *, tipo="ALGORITMO"):
    topic = f"{BASE_TOPIC}/interseccion{iid}/decision"
    payload = {
        "interseccion":     info["nombre"],
        "timestamp":        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tipo":             tipo,
        "fase_verde":       fv,
        "fase_rojo":        "FASE_CALLE" if fv == "FASE_AVENIDA" else "FASE_AVENIDA",
        "tiempo_verde_seg": tv,
        "tiempo_rojo_seg":  tr,
        "conteos":          {"av_camacho": cav, "calle": cca}
    }
    mc.publish(topic, json.dumps(payload))
    ico = "🤖" if tipo=="ALGORITMO" else "⏱️" if tipo=="FIJO" else "🟢"
    print(f"  {ico} [{tipo}] Int.{iid} | {fv} → {tv}s | "
          f"Av:{cav} Ca:{cca}")

def pub_invasion(mc, iid, info, paso, fv):
    mc.publish(f"{BASE_TOPIC}/interseccion{iid}/invasion", json.dumps({
        "interseccion":  info["nombre"],
        "timestamp":     datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "paso_invadido": paso,
        "fase_verde":    fv
    }))
    print(f"  🚨 INVASION Int.{iid}: {paso} | Verde: {fv}")

# ─── ESTADO INICIAL ───────────────────────────────────
def estado_inicial(sim_time):
    return {
        "ciclo":          VERDE_GANADOR,
        "fase_ganador":   "FASE_AVENIDA",
        "fase_perdedor":  "FASE_CALLE",
        "tiempo_estado":  PRIMER_CICLO,
        "inicio_estado":  sim_time,

        # Conteos tomados durante fase ROJA (momento correcto)
        # Se toman AL FINAL de cada fase verde, justo antes del cambio
        "conteo_av_rojo": 0,   # conteo avenida cuando estaba en ROJO
        "conteo_ca_rojo": 0,   # conteo calle cuando estaba en ROJO

        "ultimo_invasion": {},
    }

# ─── MAIN ─────────────────────────────────────────────
def main(porcentaje_invasion=15, duracion=3600):
    print("=" * 55)
    print("  TraCI v4 — Sistema Semafórico Inteligente")
    print(f"  Duración: {duracion}s | Invasión: {porcentaje_invasion}%")
    print(f"  Tiempo mínimo garantizado: {TIEMPO_MINIMO}s (normativa)")
    print("=" * 55)

    mc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
    mc.connect(BROKER, PORT, 60)
    mc.loop_start()
    print("✅ MQTT conectado")

    sumo_bin = SUMO_GUI if USE_GUI else SUMO_BIN
    cmd = [sumo_bin, "-c", CFG_FILE,
           "--step-length",          "0.1",
           "--no-warnings",          "true",
           "--end",                  str(duracion),
           "--delay",                "50",
           "--no-step-log",          "true",
           "--start",                "true",
           "--duration-log.disable", "true",
           "--time-to-teleport",     "-1"]
    if USE_GUI and os.path.exists(VIEW_FILE):
        cmd += ["--gui-settings-file", VIEW_FILE]

    traci.start(cmd)
    print("✅ SUMO iniciado\n")

    traci.simulationStep()
    sim_time    = traci.simulation.getTime()
    estados     = {i: estado_inicial(sim_time) for i in INTERSECCIONES}
    step        = 1
    modo_actual = get_modo_activo()

    # Inicio: avenida en verde, todas las calles en rojo
    print("🚦 Inicializando: Avenida en VERDE, calles en ROJO...")
    for iid, info in INTERSECCIONES.items():
        aplicar_fase(info["tls_id"], "FASE_AVENIDA", PRIMER_CICLO)
    print(f"✅ Semáforos inicializados")
    print(f"🎛️  Modo inicial: {modo_actual}\n")

    try:
        while True:
            traci.simulationStep()
            step    += 1
            sim_time = traci.simulation.getTime()

            if sim_time >= duracion:
                print(f"\n✅ Simulación completada: {sim_time:.0f}s")
                break

            # Leer modo cada N steps
            if step % CHECK_MODO_CADA == 0:
                nuevo = get_modo_activo()
                if nuevo != modo_actual:
                    print(f"\n🔄 Modo: {modo_actual} → {nuevo}\n")
                    modo_actual = nuevo
                    if modo_actual == "AVENIDA_VERDE":
                        avenida_verde_todos()

            if modo_actual == "AVENIDA_VERDE":
                if step % 500 == 0:
                    print(f"🟢 t={sim_time:.0f}s | AVENIDA VERDE activo")
                continue

            for iid, info in INTERSECCIONES.items():
                est = estados[iid]
                tls = info["tls_id"]

                # Fase verde actual
                fv_actual = est["fase_ganador"] if est["ciclo"] in [VERDE_GANADOR, AMARILLO_TRANS1] else est["fase_perdedor"]

                # ── CONTEO EN MOMENTO CORRECTO ─────────────────
                # Durante VERDE_GANADOR → contar los que esperan en ROJO (calle)
                # Durante VERDE_MINIMO  → contar los que esperan en ROJO (avenida)
                if est["ciclo"] == VERDE_GANADOR:
                    # Calle está en ROJO → contamos su acumulación
                    est["conteo_ca_rojo"] = contar(info["edges_calle"])

                elif est["ciclo"] == VERDE_MINIMO:
                    # Avenida está en ROJO → contamos su acumulación
                    est["conteo_av_rojo"] = contar(info["edges_avenida"])

                # ── INVASIONES ────────────────────────────────
                invasiones = detectar_invasion(info, fv_actual, est["ciclo"], porcentaje_invasion)
                for paso in invasiones:
                    ultimo = est["ultimo_invasion"].get(paso, 0)
                    if sim_time - ultimo >= THROTTLE_INVASION:
                        pub_invasion(mc, iid, info, paso, fv_actual)
                        est["ultimo_invasion"][paso] = sim_time

                # ── MAQUINA DE ESTADOS ─────────────────────────
                elapsed = sim_time - est["inicio_estado"]
                if elapsed < est["tiempo_estado"]:
                    continue

                # ── MODO FIJO ──────────────────────────────────
                if modo_actual == "FIJO":
                    tf = get_tiempos_fijos(iid)
                    aplicar_fase(tls, "FASE_AVENIDA", tf["tiempo_verde"])
                    pub_decision(mc, iid, info,
                                 "FASE_AVENIDA", tf["tiempo_verde"], tf["tiempo_rojo"],
                                 contar(info["edges_avenida"]),
                                 contar(info["edges_calle"]),
                                 tipo="FIJO")
                    est["inicio_estado"] = sim_time
                    est["tiempo_estado"] = tf["tiempo_verde"]
                    continue

                # ── MODO ADAPTATIVO ────────────────────────────
                if est["ciclo"] == VERDE_GANADOR:
                    # Tomar conteo final de calle (en ROJO) antes de cambiar
                    est["conteo_ca_rojo"] = contar(info["edges_calle"])
                    est["ciclo"]          = AMARILLO_TRANS1
                    est["tiempo_estado"]  = TIEMPO_AMARILLO
                    est["inicio_estado"]  = sim_time
                    aplicar_fase(tls, est["fase_ganador"], TIEMPO_AMARILLO)
                    print(f"  🟡 Int.{iid} → AMARILLO | "
                          f"Ca_rojo={est['conteo_ca_rojo']}")

                elif est["ciclo"] == AMARILLO_TRANS1:
                    # Publicar decisión del verde mínimo garantizado para la calle
                    pub_decision(mc, iid, info,
                                 est["fase_perdedor"], TIEMPO_MINIMO,
                                 TIEMPO_MINIMO, est["conteo_av_rojo"],
                                 est["conteo_ca_rojo"],
                                 tipo="MINIMO_GARANTIZADO")
                    aplicar_fase(tls, est["fase_perdedor"], TIEMPO_MINIMO)
                    est["ciclo"]         = VERDE_MINIMO
                    est["tiempo_estado"] = TIEMPO_MINIMO
                    est["inicio_estado"] = sim_time
                    print(f"  🟢 Int.{iid} → VERDE MINIMO {TIEMPO_MINIMO}s "
                          f"({est['fase_perdedor']}) — normativa")

                elif est["ciclo"] == VERDE_MINIMO:
                    # Tomar conteo final de avenida (en ROJO) antes de cambiar
                    est["conteo_av_rojo"] = contar(info["edges_avenida"])
                    est["ciclo"]          = AMARILLO_TRANS2
                    est["tiempo_estado"]  = TIEMPO_AMARILLO
                    est["inicio_estado"]  = sim_time
                    aplicar_fase(tls, est["fase_perdedor"], TIEMPO_AMARILLO)
                    print(f"  🟡 Int.{iid} → AMARILLO 2 | "
                          f"Av_rojo={est['conteo_av_rojo']}")

                elif est["ciclo"] == AMARILLO_TRANS2:
                    # MOMENTO DE DECISION: usar conteos tomados en fase ROJA
                    c_av = est["conteo_av_rojo"]
                    c_ca = est["conteo_ca_rojo"]

                    nueva_fase, t_verde  = algoritmo_semaforo(c_av, c_ca)
                    est["fase_ganador"]  = nueva_fase
                    est["fase_perdedor"] = "FASE_CALLE" if nueva_fase == "FASE_AVENIDA" else "FASE_AVENIDA"

                    aplicar_fase(tls, nueva_fase, t_verde)
                    pub_decision(mc, iid, info,
                                 nueva_fase, t_verde, TIEMPO_MINIMO,
                                 c_av, c_ca, tipo="ALGORITMO")

                    est["ciclo"]         = VERDE_GANADOR
                    est["tiempo_estado"] = t_verde
                    est["inicio_estado"] = sim_time

                    # Resetear conteos para el próximo ciclo
                    est["conteo_av_rojo"] = 0
                    est["conteo_ca_rojo"] = 0

            # Publicar conteo en tiempo real cada 10 steps (1 segundo simulacion)
            if step % 10 == 0:
                for iid, info in INTERSECCIONES.items():
                    est = estados[iid]
                    c_av = contar(info.get("edges_avenida_viz", info["edges_avenida"]))
                    c_ca = contar(info.get("edges_calle_viz", info["edges_calle"]))
                    fv   = est["fase_ganador"] if est["ciclo"] in [VERDE_GANADOR, AMARILLO_TRANS1] else est["fase_perdedor"]
                    restante = max(0, est["tiempo_estado"] - (sim_time - est["inicio_estado"]))
                    mc.publish(
                        f"{BASE_TOPIC}/interseccion{iid}/conteo",
                        json.dumps({
                            "interseccion_id": iid,
                            "sim_time":        round(sim_time, 1),
                            "conteo_avenida":  c_av,
                            "conteo_calle":    c_ca,
                            "fase_verde":      fv,
                            "ciclo":           est["ciclo"],
                            "restante":        round(restante, 1),
                        })
                    )

            # Log cada 100 steps
            if step % 100 == 0:
                print(f"\n⏱️  t={sim_time:.0f}s/{duracion}s | Modo:{modo_actual}")
                for iid, info in INTERSECCIONES.items():
                    est     = estados[iid]
                    restante = est["tiempo_estado"] - (sim_time - est["inicio_estado"])
                    fv       = est["fase_ganador"] if est["ciclo"] in [VERDE_GANADOR, AMARILLO_TRANS1] else est["fase_perdedor"]
                    print(f"     Int.{iid} | {est['ciclo']:15} | "
                          f"restante:{max(0,restante):.0f}s | "
                          f"Av_rojo:{est['conteo_av_rojo']} "
                          f"Ca_rojo:{est['conteo_ca_rojo']}")

    except KeyboardInterrupt:
        print("\n⛔ Detenido por usuario")
    except Exception as e:
        print(f"\n❌ ERROR: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
    finally:
        try: traci.close()
        except: pass
        mc.loop_stop(); mc.disconnect()
        print("✅ Cerrado")

if __name__ == "__main__":
    main(porcentaje_invasion=15, duracion=3600)
