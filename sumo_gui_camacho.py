import tkinter as tk
from tkinter import ttk, messagebox
import xml.etree.ElementTree as ET
import subprocess
import os

SUMO_HOME   = r"C:\Program Files (x86)\Eclipse\Sumo"
PROJECT_DIR = r"C:\Users\IVAN\ProyectoSUMO"
NET_FILE    = os.path.join(PROJECT_DIR, "camacho.net.xml")
ROU_FILE    = os.path.join(PROJECT_DIR, "camacho.rou.xml")
CFG_FILE    = os.path.join(PROJECT_DIR, "camacho.sumocfg")
TRACI_FILE  = os.path.join(PROJECT_DIR, "traci_semaforo.py")
SUMO_GUI    = os.path.join(SUMO_HOME, "bin", "sumo-gui.exe")

FLOWS = [
    ("Av. Camacho — Subida completa (Int.1→Int.4)",  "-29263596#0", "44557408#1",  "#fff0f0"),
    ("Av. Camacho — Subida dobla en C. Bueno",        "-29263596#0", "440060630",   "#fff0f0"),
    ("Av. Camacho — Subida dobla en C. Loayza",       "-29263596#0", "440060632",   "#fff0f0"),
    ("Av. Camacho — Subida dobla en C. Colon",        "-29263596#0", "440060634#0", "#fff0f0"),
    ("Av. Camacho — Bajada completa (Int.4→Int.1)",   "31279952#1",  "1229897322",  "#ffe8e8"),
    ("Av. Camacho — Bajada dobla en C. Colon",        "31279952#1",  "440060634#0", "#ffe8e8"),
    ("Av. Camacho — Bajada dobla en C. Loayza",       "31279952#1",  "440060632",   "#ffe8e8"),
    ("Av. Camacho — Bajada dobla en C. Bueno",        "31279952#1",  "440060630",   "#ffe8e8"),
    ("Calle Bueno — Atraviesa Av. Camacho",           "602931753#0", "440060630",   "#f0f4ff"),
    ("Calle Bueno — Dobla a subida Camacho",          "602931753#0", "44557408#1",  "#f0f4ff"),
    ("Calle Bueno — Dobla a bajada Camacho",          "602931753#0", "1229897322",  "#f0f4ff"),
    ("Calle Loayza — Atraviesa Av. Camacho",          "44411414#1",  "440060632",   "#f0fff4"),
    ("Calle Loayza — Dobla a subida Camacho",         "44411414#1",  "44557408#1",  "#f0fff4"),
    ("Calle Loayza — Dobla a bajada Camacho",         "44411414#1",  "1229897322",  "#f0fff4"),
    ("Calle Colon — Atraviesa Av. Camacho",           "741967150#1", "440060634#0", "#fffdf0"),
    ("Calle Colon — Dobla a subida Camacho",          "741967150#1", "44557408#1",  "#fffdf0"),
    ("Calle Colon — Dobla a bajada Camacho",          "741967150#1", "1229897322",  "#fffdf0"),
    ("Calle Ayacucho — Entra a Av. Camacho subida",   "31279952#1",  "44557408#1",  "#fdf0ff"),
]

DEFAULTS_PICO   = [800,200,150,150, 700,130,120,100, 300,100,100, 250,80,80, 200,70,70, 150]
DEFAULTS_NORMAL = [400,100, 80, 80, 350, 70, 60, 50, 150, 50, 50, 120,40,40, 100,35,35,  80]

PCTS = {"minibus": 0.60, "auto": 0.30, "moto": 0.10}

def generar_rou_xml(valores_veh, duracion):
    root = ET.Element("routes")
    ET.SubElement(root, "vType", {
        "id": "auto", "accel": "2.6", "decel": "4.5", "sigma": "0.5",
        "length": "4.5", "minGap": "2.5", "maxSpeed": "50",
        "guiShape": "passenger", "color": "0.2,0.4,0.9",
    })
    ET.SubElement(root, "vType", {
        "id": "minibus", "accel": "1.8", "decel": "4.0", "sigma": "0.5",
        "length": "6.0", "minGap": "3.0", "maxSpeed": "40",
        "guiShape": "delivery", "color": "0.9,0.6,0.1",
    })
    ET.SubElement(root, "vType", {
        "id": "moto", "accel": "3.5", "decel": "5.0", "sigma": "0.6",
        "length": "2.5", "minGap": "1.5", "maxSpeed": "60",
        "guiShape": "motorcycle", "color": "0.8,0.1,0.1",
    })
    for i, (label, origen, destino, _) in enumerate(FLOWS):
        vph_total = valores_veh[i].get().strip()
        if not vph_total or int(vph_total) == 0:
            continue
        vph_total = int(vph_total)
        for tipo, pct in PCTS.items():
            vph = max(1, int(vph_total * pct))
            ET.SubElement(root, "flow", {
                "id": f"flow_{i}_{tipo}", "type": tipo,
                "from": origen, "to": destino,
                "begin": "0", "end": str(duracion),
                "vehsPerHour": str(vph),
                "departLane": "best", "departSpeed": "max", "arrivalPos": "max",
            })
    tree = ET.ElementTree(root)
    ET.indent(tree, space="    ")
    tree.write(ROU_FILE, encoding="utf-8", xml_declaration=True)

def generar_sumocfg(duracion, step_length):
    cfg = ET.Element("configuration")
    inp = ET.SubElement(cfg, "input")
    ET.SubElement(inp, "net-file",         {"value": NET_FILE})
    ET.SubElement(inp, "route-files",      {"value": ROU_FILE})
    # Agregar pasos peatonales si existe el archivo
    add_file = os.path.join(PROJECT_DIR, "camacho_pasos.add.xml")
    if os.path.exists(add_file):
        ET.SubElement(inp, "additional-files", {"value": add_file})
    time_el = ET.SubElement(cfg, "time")
    ET.SubElement(time_el, "begin",        {"value": "0"})
    ET.SubElement(time_el, "end",          {"value": str(duracion)})
    ET.SubElement(time_el, "step-length",  {"value": str(step_length)})
    report = ET.SubElement(cfg, "report")
    ET.SubElement(report, "verbose",       {"value": "true"})
    tree = ET.ElementTree(cfg)
    ET.indent(tree, space="    ")
    tree.write(CFG_FILE, encoding="utf-8", xml_declaration=True)

def lanzar_simulacion(valores_veh, var_duracion, var_step,
                      var_invasion, var_modo, var_preset):
    # Validar
    for i, (label, _, _, _) in enumerate(FLOWS):
        val = valores_veh[i].get().strip()
        if val and not val.isdigit():
            messagebox.showerror("Error", f"Valor inválido en:\n{label}")
            return
    try:
        duracion = int(var_duracion.get())
        if duracion <= 0: raise ValueError
    except ValueError:
        messagebox.showerror("Error", "Duración inválida.")
        return
    try:
        step = float(var_step.get())
        if step <= 0 or step > 1: raise ValueError
    except ValueError:
        messagebox.showerror("Error", "Step-length inválido (0.01 - 1.0)")
        return
    try:
        invasion = int(var_invasion.get())
        if invasion < 0 or invasion > 100: raise ValueError
    except ValueError:
        messagebox.showerror("Error", "Porcentaje invasión debe ser 0-100")
        return

    generar_rou_xml(valores_veh, duracion)
    generar_sumocfg(duracion, step)

    # Actualizar porcentaje de invasión en traci_semaforo.py
    if os.path.exists(TRACI_FILE):
        with open(TRACI_FILE, "r", encoding="utf-8") as f:
            contenido = f.read()
        # Reemplazar la línea de porcentaje
        import re
        contenido = re.sub(
            r'main\(porcentaje_invasion=\d+\)',
            f'main(porcentaje_invasion={invasion}, duracion={duracion})',
            contenido
        )
        with open(TRACI_FILE, "w", encoding="utf-8") as f:
            f.write(contenido)

    # Lanzar TraCI en lugar de SUMO directamente
    modo = var_modo.get()
    if modo == "Con TraCI (Sistema Inteligente)":
        cmd = ["py", TRACI_FILE]
        cwd = PROJECT_DIR
    else:
        cmd = [SUMO_GUI, "-c", CFG_FILE]
        cwd = PROJECT_DIR

    try:
        subprocess.Popen(cmd, cwd=cwd)
        messagebox.showinfo("Simulación lanzada",
            f"✅ Simulación iniciada\n"
            f"Modo: {modo}\n"
            f"Duración: {duracion}s | Step: {step}s\n"
            f"Invasión: {invasion}%\n"
            f"Minibus 60% | Auto 30% | Moto 10%")
    except Exception as e:
        messagebox.showerror("Error", f"No se pudo iniciar:\n{e}")

def cargar_defaults(valores_veh, preset):
    vals = DEFAULTS_PICO if preset == "Hora pico" else DEFAULTS_NORMAL
    for i, v in enumerate(vals):
        if i < len(valores_veh):
            valores_veh[i].set(str(v))

# ─── VENTANA ──────────────────────────────────────────
root = tk.Tk()
root.title("Sistema Semafórico Inteligente — Av. Camacho")
root.resizable(False, False)

# Cabecera
header = tk.Frame(root, bg="#1a237e", pady=10)
header.pack(fill="x")
tk.Label(header, text="🚦 Simulador Av. Eliodoro Camacho",
         bg="#1a237e", fg="white",
         font=("Segoe UI", 14, "bold")).pack()
leyenda = tk.Frame(header, bg="#1a237e")
leyenda.pack(pady=4)
for txt, color in [("Minibus 60%","#f5a623"),("Auto 30%","#4a90d9"),("Moto 10%","#d0021b")]:
    tk.Label(leyenda, text=f"  {txt}  ", bg=color, fg="white",
             font=("Segoe UI", 8, "bold"), padx=6, pady=2).pack(side="left", padx=4)

# Panel con scroll
container = tk.Frame(root)
container.pack(fill="both", expand=True, padx=10, pady=8)
canvas    = tk.Canvas(container, width=760, height=340)
scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
scroll_frame = tk.Frame(canvas)
scroll_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
canvas.configure(yscrollcommand=scrollbar.set)
canvas.pack(side="left", fill="both", expand=True)
scrollbar.pack(side="right", fill="y")
canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1*(e.delta/120)), "units"))

# Encabezados
for col, (txt, w) in enumerate([("Edge / Ruta",46),("Origen",14),("Destino",14),("Veh/hora",9)]):
    tk.Label(scroll_frame, text=txt, font=("Segoe UI", 9, "bold"),
             width=w, anchor="w", bg="#e8eaf6").grid(row=0, column=col, padx=2, pady=2, sticky="w")

# Filas
valores_veh = []
for i, (label, origen, destino, color) in enumerate(FLOWS):
    default = DEFAULTS_PICO[i] if i < len(DEFAULTS_PICO) else 100
    var = tk.StringVar(value=str(default))
    valores_veh.append(var)
    tk.Label(scroll_frame, text=label,   font=("Segoe UI",9), anchor="w", bg=color, width=46).grid(row=i+1, column=0, padx=2, pady=1, sticky="w")
    tk.Label(scroll_frame, text=origen,  font=("Courier",8),  anchor="w", bg=color, width=14, fg="#333").grid(row=i+1, column=1, padx=2, pady=1)
    tk.Label(scroll_frame, text=destino, font=("Courier",8),  anchor="w", bg=color, width=14, fg="#333").grid(row=i+1, column=2, padx=2, pady=1)
    tk.Entry(scroll_frame, textvariable=var, width=9, justify="center", font=("Segoe UI",9)).grid(row=i+1, column=3, padx=2, pady=1)

# Panel inferior
bottom = tk.Frame(root, bg="#f0f0f0", pady=8)
bottom.pack(fill="x", padx=10)

# Fila 1: Duración, Step, Invasión
tk.Label(bottom, text="Duración (seg):", bg="#f0f0f0", font=("Segoe UI",9)).grid(row=0, column=0, sticky="w", padx=6)
var_duracion = tk.StringVar(value="3600")
tk.Entry(bottom, textvariable=var_duracion, width=7, justify="center", font=("Segoe UI",9)).grid(row=0, column=1, padx=4)

tk.Label(bottom, text="Step-length:", bg="#f0f0f0", font=("Segoe UI",9)).grid(row=0, column=2, sticky="w", padx=(12,4))
var_step = tk.StringVar(value="0.1")
ttk.Combobox(bottom, textvariable=var_step, width=7,
    values=["0.01","0.05","0.1","0.25","0.5","1.0"], state="normal").grid(row=0, column=3, padx=4)
tk.Label(bottom, text="(menor=más fluido)", bg="#f0f0f0", font=("Segoe UI",8), fg="#666").grid(row=0, column=4, padx=2)

tk.Label(bottom, text="% Invasión:", bg="#f0f0f0", font=("Segoe UI",9)).grid(row=0, column=5, sticky="w", padx=(12,4))
var_invasion = tk.StringVar(value="15")
tk.Spinbox(bottom, from_=0, to=100, textvariable=var_invasion,
           width=5, font=("Segoe UI",9)).grid(row=0, column=6, padx=4)
tk.Label(bottom, text="% (0-100)", bg="#f0f0f0", font=("Segoe UI",8), fg="#666").grid(row=0, column=7, padx=2)

# Fila 2: Modo lanzamiento, Preset
tk.Label(bottom, text="Lanzar con:", bg="#f0f0f0", font=("Segoe UI",9)).grid(row=1, column=0, sticky="w", padx=6, pady=(6,0))
var_modo = tk.StringVar(value="Con TraCI (Sistema Inteligente)")
ttk.Combobox(bottom, textvariable=var_modo, width=30,
    values=[
        "Con TraCI (Sistema Inteligente)",
        "Solo SUMO-GUI (sin algoritmo)",
    ], state="readonly").grid(row=1, column=1, columnspan=4, padx=4, pady=(6,0), sticky="w")

tk.Label(bottom, text="Preset:", bg="#f0f0f0", font=("Segoe UI",9)).grid(row=1, column=5, sticky="w", padx=(12,4), pady=(6,0))
var_preset = tk.StringVar(value="Hora pico")
ttk.Combobox(bottom, textvariable=var_preset, width=12,
    values=["Hora pico","Hora normal"], state="readonly").grid(row=1, column=6, padx=4, pady=(6,0))
tk.Button(bottom, text="Cargar", font=("Segoe UI",8),
    command=lambda: cargar_defaults(valores_veh, var_preset.get()),
    bg="#e3f2fd", relief="flat", padx=6).grid(row=1, column=7, padx=4, pady=(6,0))

# Info normativa
info = tk.Frame(root, bg="#e8f5e9", pady=4)
info.pack(fill="x", padx=10)
tk.Label(info,
    text="✅ Normativa aplicada: Tiempo mínimo garantizado 10s para calle transversal aunque no haya vehículos",
    bg="#e8f5e9", fg="#2e7d32", font=("Segoe UI", 8)).pack()

# Botón lanzar
btn_frame = tk.Frame(root, pady=10)
btn_frame.pack()
tk.Button(btn_frame,
    text="  ▶  Generar archivos y lanzar simulación",
    font=("Segoe UI", 11, "bold"),
    bg="#1a237e", fg="white",
    padx=20, pady=8, relief="flat", cursor="hand2",
    command=lambda: lanzar_simulacion(
        valores_veh, var_duracion, var_step,
        var_invasion, var_modo, var_preset
    )
).pack()

tk.Label(root, text=f"Proyecto: {PROJECT_DIR}", font=("Segoe UI",7), fg="#999").pack(pady=(0,4))

root.mainloop()
