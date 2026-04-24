"""
app.py - Diccionario de Equivalencias DFV
Corre en: python app.py → http://localhost:5000
"""

import json
import os
import sqlite3
import requests
from pathlib import Path
from flask import Flask, render_template, jsonify, request

app = Flask(__name__)

# ── Config ──────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "diccionario.db"
LABS_JSON = BASE_DIR / "labs_data.json"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

# ── DB Init ─────────────────────────────────────────────────────
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS equivalencias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            laboratorio TEXT NOT NULL,
            nombre_lab TEXT NOT NULL,
            id_catalogo TEXT,
            nombre_catalogo TEXT,
            proveedor_ids TEXT,
            score REAL DEFAULT 0,
            status TEXT DEFAULT 'empty',
            UNIQUE(laboratorio, nombre_lab)
        )
    """)
    # Migración: agregar columna si no existe
    try:
        c.execute("ALTER TABLE equivalencias ADD COLUMN proveedor_ids TEXT")
    except Exception:
        pass
    c.execute("""
        CREATE TABLE IF NOT EXISTS labs_extra (
            nombre TEXT PRIMARY KEY,
            dominio TEXT,
            proveedor_ids TEXT
        )
    """)
    # Migración
    try:
        c.execute("ALTER TABLE labs_extra ADD COLUMN proveedor_ids TEXT")
    except Exception:
        pass
    c.execute("""
        CREATE TABLE IF NOT EXISTS productos_extra (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            laboratorio TEXT NOT NULL,
            nombre_lab TEXT NOT NULL,
            UNIQUE(laboratorio, nombre_lab)
        )
    """)
    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ── Load labs data ───────────────────────────────────────────────
with open(LABS_JSON, encoding="utf-8") as f:
    LABS_DATA = json.load(f)

LISTA_LAB = {d["lab"]: list(d["productos_lab"]) for d in LABS_DATA}
CATALOGO = {d["lab"]: d["catalogo"] for d in LABS_DATA}
LAB_NAMES = [d["lab"] for d in LABS_DATA]
PROVEEDOR_IDS = {d["lab"]: d.get("proveedor_ids", []) for d in LABS_DATA}

def save_labs_data():
    """Persiste el estado actual de LABS_DATA en el JSON."""
    data = []
    for lab in LAB_NAMES:
        data.append({
            "lab": lab,
            "proveedor_ids": PROVEEDOR_IDS.get(lab, []),
            "productos_lab": LISTA_LAB.get(lab, []),
            "catalogo": CATALOGO.get(lab, [])
        })
    with open(LABS_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# Cargar labs extra persistidos en DB (labs añadidos via UI que no están en el JSON original)
def load_labs_extra():
    try:
        import json as _json
        conn = get_db()
        rows = conn.execute("SELECT nombre, proveedor_ids FROM labs_extra").fetchall()
        conn.close()
        for r in rows:
            lab = r["nombre"]
            ids = []
            try:
                ids = _json.loads(r["proveedor_ids"] or "[]")
            except Exception:
                pass
            if lab not in LAB_NAMES:
                LAB_NAMES.append(lab)
            if lab not in LISTA_LAB:
                LISTA_LAB[lab] = []
            if lab not in CATALOGO:
                CATALOGO[lab] = []
            if lab not in PROVEEDOR_IDS:
                PROVEEDOR_IDS[lab] = ids
    except Exception:
        pass

# Cargar productos extra persistidos en DB
def load_productos_extra():
    try:
        conn = get_db()
        rows = conn.execute("SELECT laboratorio, nombre_lab FROM productos_extra").fetchall()
        conn.close()
        for r in rows:
            lab, nombre = r["laboratorio"], r["nombre_lab"]
            if lab not in LISTA_LAB:
                LISTA_LAB[lab] = []
            if nombre not in LISTA_LAB[lab]:
                LISTA_LAB[lab].append(nombre)
    except Exception:
        pass

# ── Routes ───────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/labs")
def api_labs():
    conn = get_db()
    rows = conn.execute("SELECT laboratorio, status, COUNT(*) as cnt FROM equivalencias WHERE status='confirmed' GROUP BY laboratorio").fetchall()
    conn.close()
    confirmed = {r["laboratorio"]: r["cnt"] for r in rows}

    # Extra labs from DB
    conn = get_db()
    extra = [r["nombre"] for r in conn.execute("SELECT nombre FROM labs_extra").fetchall()]
    conn.close()

    labs = []
    seen = set()
    for lab in LAB_NAMES + extra:
        if lab in seen:
            continue
        seen.add(lab)
        total = len(LISTA_LAB.get(lab, []))
        mapped = confirmed.get(lab, 0)
        labs.append({"name": lab, "total": total, "mapped": mapped, "proveedor_ids": PROVEEDOR_IDS.get(lab, [])})
    return jsonify(labs)

@app.route("/api/lab/<path:lab_name>")
def api_lab(lab_name):
    productos = LISTA_LAB.get(lab_name, [])
    catalogo = CATALOGO.get(lab_name, [])

    conn = get_db()
    rows = conn.execute(
        "SELECT nombre_lab, id_catalogo, nombre_catalogo, score, status FROM equivalencias WHERE laboratorio=?",
        (lab_name,)
    ).fetchall()
    conn.close()

    dict_map = {r["nombre_lab"]: dict(r) for r in rows}

    result = []
    for p in productos:
        d = dict_map.get(p, {})
        result.append({
            "nombre_lab": p,
            "id_catalogo": d.get("id_catalogo", ""),
            "nombre_catalogo": d.get("nombre_catalogo", ""),
            "score": d.get("score", 0),
            "status": d.get("status", "empty")
        })

    return jsonify({"productos": result, "catalogo": catalogo})

@app.route("/api/map", methods=["POST"])
def api_map():
    data = request.json
    lab = data["laboratorio"]
    nombre_lab = data["nombre_lab"]
    id_catalogo = data.get("id_catalogo", "")
    nombre_catalogo = data.get("nombre_catalogo", "")
    import json as _json
    prov_ids = _json.dumps(PROVEEDOR_IDS.get(lab, []))

    conn = get_db()
    if id_catalogo:
        conn.execute("""
            INSERT INTO equivalencias (laboratorio, nombre_lab, id_catalogo, nombre_catalogo, proveedor_ids, score, status)
            VALUES (?, ?, ?, ?, ?, 1.0, 'confirmed')
            ON CONFLICT(laboratorio, nombre_lab) DO UPDATE SET
                id_catalogo=excluded.id_catalogo,
                nombre_catalogo=excluded.nombre_catalogo,
                proveedor_ids=excluded.proveedor_ids,
                score=1.0, status='confirmed'
        """, (lab, nombre_lab, id_catalogo, nombre_catalogo, prov_ids))
    else:
        conn.execute("DELETE FROM equivalencias WHERE laboratorio=? AND nombre_lab=?", (lab, nombre_lab))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/confirm", methods=["POST"])
def api_confirm():
    data = request.json
    lab = data["laboratorio"]
    nombre_lab = data["nombre_lab"]
    conn = get_db()
    conn.execute(
        "UPDATE equivalencias SET status='confirmed', score=1.0 WHERE laboratorio=? AND nombre_lab=? AND status='suggested'",
        (lab, nombre_lab)
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/confirm_all/<path:lab_name>", methods=["POST"])
def api_confirm_all(lab_name):
    conn = get_db()
    c = conn.execute(
        "UPDATE equivalencias SET status='confirmed', score=1.0 WHERE laboratorio=? AND status='suggested'",
        (lab_name,)
    )
    count = c.rowcount
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "confirmed": count})

@app.route("/api/ai_match", methods=["POST"])
def api_ai_match():
    data = request.json
    lab = data["laboratorio"]
    productos = data["productos"]   # lista de nombres sin mapear
    catalogo = data["catalogo"]     # lista de {id, descripcion}

    api_key = request.headers.get("X-API-Key", ANTHROPIC_API_KEY)
    if not api_key:
        return jsonify({"error": "ANTHROPIC_API_KEY no configurada. Ingresala en la barra lateral."}), 400

    prompt = f"""Tenés dos listas de productos del laboratorio {lab}.

LISTA DEL LAB (nombres que mandan en los transfers):
{chr(10).join(f'- {p}' for p in productos)}

CATÁLOGO INTERNO (formato [ID] DESCRIPCION):
{chr(10).join(f'[{p["id"]}] {p["descripcion"]}' for p in catalogo)}

Para cada producto del lab, encontrá el mejor match en el catálogo interno.
Respondé SOLO en JSON válido, sin markdown ni texto adicional:
[{{"nombre_lab":"...","id_catalogo":"...","nombre_catalogo":"...","score":0.95}}]
Score: 1.0=perfecto, 0.8-0.99=muy probable, <0.5=sin match (usar id_catalogo:null)."""

    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"Content-Type": "application/json",
                     "x-api-key": request.headers.get("X-API-Key", ANTHROPIC_API_KEY),
                     "anthropic-version": "2023-06-01"},
            json={"model": "claude-sonnet-4-6", "max_tokens": 2000,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=60
        )
        result = resp.json()
        if "error" in result:
            return jsonify({"error": f"Anthropic: {result['error'].get('message', result['error'])}"}), 500
        text = result["content"][0]["text"].strip()
        text = text.replace("```json", "").replace("```", "").strip()
        matches = json.loads(text)

        # Guardar sugerencias en DB
        conn = get_db()
        saved = 0
        import json as _json
        prov_ids = _json.dumps(PROVEEDOR_IDS.get(lab, []))
        for m in matches:
            if m.get("id_catalogo") and m.get("score", 0) >= 0.5:
                conn.execute("""
                    INSERT INTO equivalencias (laboratorio, nombre_lab, id_catalogo, nombre_catalogo, proveedor_ids, score, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'suggested')
                    ON CONFLICT(laboratorio, nombre_lab) DO UPDATE SET
                        id_catalogo=excluded.id_catalogo,
                        nombre_catalogo=excluded.nombre_catalogo,
                        proveedor_ids=excluded.proveedor_ids,
                        score=excluded.score, status='suggested'
                    WHERE status != 'confirmed'
                """, (lab, m["nombre_lab"], m["id_catalogo"], m["nombre_catalogo"], prov_ids, m["score"]))
                saved += 1
        conn.commit()
        conn.close()
        return jsonify({"ok": True, "processed": len(matches), "saved": saved})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@app.route("/api/add_product", methods=["POST"])
def api_add_product():
    data = request.json
    lab = data["laboratorio"]
    nombre_lab = data["nombre_lab"].strip()
    id_catalogo = data.get("id_catalogo", "").strip()
    nombre_catalogo = data.get("nombre_catalogo", "").strip()
    if not nombre_lab:
        return jsonify({"error": "nombre vacío"}), 400
    if lab not in LISTA_LAB:
        LISTA_LAB[lab] = []
    if nombre_lab not in LISTA_LAB[lab]:
        LISTA_LAB[lab].append(nombre_lab)
    # Si viene con equivalencia manual, agregarla al catálogo del lab
    if id_catalogo and nombre_catalogo:
        if lab not in CATALOGO:
            CATALOGO[lab] = []
        if not any(c["id"] == id_catalogo for c in CATALOGO[lab]):
            CATALOGO[lab].append({"id": id_catalogo, "descripcion": nombre_catalogo})
    # Persistir en DB
    import json as _json
    prov_ids = _json.dumps(PROVEEDOR_IDS.get(lab, []))
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO productos_extra (laboratorio, nombre_lab) VALUES (?, ?)", (lab, nombre_lab))
    # Si viene con equivalencia, guardarla en equivalencias
    if id_catalogo and nombre_catalogo:
        conn.execute("""
            INSERT INTO equivalencias (laboratorio, nombre_lab, id_catalogo, nombre_catalogo, proveedor_ids, score, status)
            VALUES (?, ?, ?, ?, ?, 1.0, 'confirmed')
            ON CONFLICT(laboratorio, nombre_lab) DO UPDATE SET
                id_catalogo=excluded.id_catalogo,
                nombre_catalogo=excluded.nombre_catalogo,
                proveedor_ids=excluded.proveedor_ids,
                score=1.0, status='confirmed'
        """, (lab, nombre_lab, id_catalogo, nombre_catalogo, prov_ids))
    conn.commit()
    conn.close()
    # Guardar en JSON
    save_labs_data()
    return jsonify({"ok": True})

@app.route("/api/delete_product", methods=["POST"])
def api_delete_product():
    data = request.json
    lab = data.get("laboratorio", "")
    nombre_lab = data.get("nombre_lab", "").strip()
    if not lab or not nombre_lab:
        return jsonify({"error": "datos incompletos"}), 400
    # Remover de memoria
    if lab in LISTA_LAB and nombre_lab in LISTA_LAB[lab]:
        LISTA_LAB[lab].remove(nombre_lab)
    # Remover de DB
    conn = get_db()
    conn.execute("DELETE FROM equivalencias WHERE laboratorio=? AND nombre_lab=?", (lab, nombre_lab))
    conn.execute("DELETE FROM productos_extra WHERE laboratorio=? AND nombre_lab=?", (lab, nombre_lab))
    conn.commit()
    conn.close()
    save_labs_data()
    return jsonify({"ok": True})

@app.route("/api/add_lab", methods=["POST"])
def api_add_lab():
    data = request.json
    nombre = data["nombre"].strip()
    dominio = data.get("dominio", "").strip()
    prov_ids = data.get("proveedor_ids", [])
    if not nombre:
        return jsonify({"error": "nombre vacío"}), 400
    if nombre not in LAB_NAMES:
        LAB_NAMES.append(nombre)
        LISTA_LAB[nombre] = []
        CATALOGO[nombre] = []
        PROVEEDOR_IDS[nombre] = prov_ids
        # Guardar en JSON
        save_labs_data()
    import json as _json
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO labs_extra (nombre, dominio, proveedor_ids) VALUES (?, ?, ?)",
                 (nombre, dominio, _json.dumps(prov_ids)))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/update_lab_ids", methods=["POST"])
def api_update_lab_ids():
    import json as _json
    data = request.json
    nombre = data.get("nombre", "").strip()
    prov_ids = data.get("proveedor_ids", [])
    if not nombre:
        return jsonify({"error": "nombre vacío"}), 400
    PROVEEDOR_IDS[nombre] = prov_ids
    save_labs_data()
    conn = get_db()
    conn.execute("UPDATE equivalencias SET proveedor_ids = ? WHERE laboratorio = ?",
                 (_json.dumps(prov_ids), nombre))
    conn.execute("INSERT OR REPLACE INTO labs_extra (nombre, proveedor_ids) VALUES (?, ?)",
                 (nombre, _json.dumps(prov_ids)))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/delete_lab", methods=["POST"])
def api_delete_lab():
    import json as _json
    data = request.json
    nombre = data.get("nombre", "").strip()
    if not nombre:
        return jsonify({"error": "nombre vacío"}), 400
    # Remover de memoria
    if nombre in LAB_NAMES:
        LAB_NAMES.remove(nombre)
    LISTA_LAB.pop(nombre, None)
    CATALOGO.pop(nombre, None)
    PROVEEDOR_IDS.pop(nombre, None)
    save_labs_data()
    # Remover de DB
    conn = get_db()
    conn.execute("DELETE FROM labs_extra WHERE nombre = ?", (nombre,))
    conn.execute("DELETE FROM equivalencias WHERE laboratorio = ?", (nombre,))
    conn.execute("DELETE FROM productos_extra WHERE laboratorio = ?", (nombre,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/export")
def api_export():
    conn = get_db()
    rows = conn.execute("SELECT laboratorio, nombre_lab, id_catalogo, nombre_catalogo, proveedor_ids, score, status FROM equivalencias WHERE id_catalogo IS NOT NULL AND id_catalogo != ''").fetchall()
    conn.close()
    lines = ["laboratorio,nombre_lab,id_catalogo,nombre_catalogo,proveedor_ids,score,status"]
    for r in rows:
        lines.append(f'"{r["laboratorio"]}","{r["nombre_lab"]}","{r["id_catalogo"]}","{r["nombre_catalogo"]}","{r["proveedor_ids"] or ""}",{r["score"]},{r["status"]}')
    csv_content = "\n".join(lines)
    from flask import Response
    return Response(csv_content, mimetype="text/csv",
                    headers={"Content-Disposition": "attachment;filename=equivalencias_dfv.csv"})

@app.route("/api/import", methods=["POST"])
def api_import():
    file = request.files.get("file")
    if not file:
        return jsonify({"error": "no file"}), 400
    content = file.read().decode("utf-8-sig")
    lines = content.strip().split("\n")[1:]
    conn = get_db()
    count = 0
    for line in lines:
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) >= 4:
            lab, nombre_lab, id_cat, nombre_cat = parts[0], parts[1], parts[2], parts[3]
            score = float(parts[4]) if len(parts) > 4 else 1.0
            if id_cat:
                conn.execute("""
                    INSERT INTO equivalencias (laboratorio, nombre_lab, id_catalogo, nombre_catalogo, score, status)
                    VALUES (?, ?, ?, ?, ?, 'confirmed')
                    ON CONFLICT(laboratorio, nombre_lab) DO UPDATE SET
                        id_catalogo=excluded.id_catalogo, nombre_catalogo=excluded.nombre_catalogo,
                        score=excluded.score, status='confirmed'
                """, (lab, nombre_lab, id_cat, nombre_cat, score))
                count += 1
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "imported": count})

@app.route("/api/stats")
def api_stats():
    conn = get_db()
    total_mapped = conn.execute("SELECT COUNT(*) FROM equivalencias WHERE status='confirmed'").fetchone()[0]
    total_suggested = conn.execute("SELECT COUNT(*) FROM equivalencias WHERE status='suggested'").fetchone()[0]
    conn.close()
    total_prods = sum(len(v) for v in LISTA_LAB.values())
    return jsonify({
        "total_labs": len(LAB_NAMES),
        "total_productos": total_prods,
        "mapeados": total_mapped,
        "sugeridos": total_suggested,
        "pendientes": total_prods - total_mapped
    })

if __name__ == "__main__":
    init_db()
    load_labs_extra()
    load_productos_extra()
    save_labs_data()  # Sincroniza labs_extra al JSON al arrancar
    print("=" * 50)
    print("  Diccionario de Equivalencias DFV")
    print("  http://localhost:5000")
    print("=" * 50)
    app.run(debug=True, port=5000)
