"""
Busca pares de edges conectados en cada zona usando duarouter
para verificar qué rutas son realmente válidas
"""
import subprocess, os, xml.etree.ElementTree as ET, math

PROJECT_DIR = r"C:\Users\IVAN\ProyectoSUMO_Centro"
NET_FILE    = os.path.join(PROJECT_DIR, "centro.net.xml")
SUMO_HOME   = r"C:\Program Files (x86)\Eclipse\Sumo"
DUAROUTER   = os.path.join(SUMO_HOME, "bin", "duarouter.exe")

# Zonas problemáticas con sus coordenadas
ZONAS = {
    "Plaza_Estudiante": (2306.92, 878.78),
    "Perez_Velasco":    (1720.72, 1766.10),
    "San_Pedro":        (1875.62, 1069.66),
}

# Cargar edges de la red
tree = ET.parse(NET_FILE)
edges_red = []
for edge in tree.findall('edge'):
    eid = edge.get('id')
    if not eid or eid.startswith(':'): continue
    lanes = edge.findall('lane')
    if not lanes: continue
    shape = lanes[0].get('shape', '')
    if not shape: continue
    pts = [tuple(map(float, p.split(','))) for p in shape.split()]
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    edges_red.append((eid, cx, cy, len(lanes)))

for zona, (zx, zy) in ZONAS.items():
    print(f"\n{'='*55}")
    print(f"ZONA: {zona}")
    print(f"{'='*55}")

    # Tomar los 8 edges más cercanos
    cercanos = sorted([
        (math.sqrt((cx-zx)**2+(cy-zy)**2), eid, nl)
        for eid, cx, cy, nl in edges_red
    ])[:8]

    print("Edges cercanos:")
    for dist, eid, nl in cercanos:
        print(f"  {eid:35} | {nl} carriles | {dist:.0f}m")

    # Probar conectividad entre pares
    trips_xml = '<?xml version="1.0"?>\n<trips>\n'
    n = 0
    for i, (_, eid1, _) in enumerate(cercanos):
        for j, (_, eid2, _) in enumerate(cercanos):
            if i != j:
                trips_xml += f'    <trip id="t{n}" from="{eid1}" to="{eid2}" depart="0"/>\n'
                n += 1
    trips_xml += '</trips>\n'

    trips_file  = os.path.join(PROJECT_DIR, f"tmp_{zona}_trips.xml")
    routes_file = os.path.join(PROJECT_DIR, f"tmp_{zona}_routes.xml")

    with open(trips_file, 'w') as f:
        f.write(trips_xml)

    result = subprocess.run([
        DUAROUTER,
        "--net-file",    NET_FILE,
        "--route-files", trips_file,
        "--output-file", routes_file,
        "--ignore-errors", "true",
        "--no-warnings",   "true",
    ], capture_output=True, text=True)

    # Ver rutas válidas
    try:
        rt = ET.parse(routes_file)
        validos = [(v.get('id'), v.find('route').get('edges','').split()[0],
                    v.find('route').get('edges','').split()[-1])
                   for v in rt.findall('vehicle')]
        print(f"\nPares CONECTADOS ({len(validos)}/{n}):")
        for vid, orig, dest in validos[:6]:
            print(f"  ✅ {orig:30} → {dest}")
    except:
        print("  ❌ Sin rutas válidas")

    # Limpiar
    for f in [trips_file, routes_file]:
        try: os.remove(f)
        except: pass
