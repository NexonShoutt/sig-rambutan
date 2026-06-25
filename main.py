import json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import psycopg2
from psycopg2.extras import RealDictCursor

# Ini yang bikin Swagger UI lu keren
app = FastAPI(
    title="SIG Kesesuaian Lahan Rambutan",
    description="API Spasial untuk Analisis Lahan Rambutan di Maros",
    version="1.0.0"
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

DATABASE_URL = "postgresql://macm3@127.0.0.1:5432/db_rambutan"

def get_db():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

# ==========================================
# 1. GET /layers (Daftar Layer)
# ==========================================
@app.get("/layers", tags=["Metadata"])
def get_layers():
    return {
        "layers": ["administrasi_wilayah", "curah_hujan", "kemiringan_lereng", "pola_ruang", "kesesuaian_lahan"]
    }

# ==========================================
# 2. GET /layer/{nama_layer}/geojson
# ==========================================
@app.get("/layer/{nama_layer}/geojson", tags=["Data GeoJSON"])
def get_layer_geojson(nama_layer: str):
    conn = get_db()
    cur = conn.cursor()
    query = f"""
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(ST_AsGeoJSON(t.*)::json), '[]'::json)
        ) FROM {nama_layer} AS t;
    """
    cur.execute(query)
    result = cur.fetchone()
    cur.close()
    conn.close()
    return result['json_build_object']

# ==========================================
# 3. GET /suitability (Klik Peta -> Muncul Info)
# ==========================================
@app.get("/suitability", tags=["Analisis Spasial"])
def get_suitability(lat: float, lon: float):
    conn = get_db()
    cur = conn.cursor()
    # Mencari irisan titik (lat, lon) dengan ke-5 layer
    query = """
        SELECT 
            (SELECT "suai_lahan" FROM kesesuaian_lahan WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1) as kesesuaian,
            (SELECT "namobj" FROM pola_ruang WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1) as pola_ruang,
            (SELECT "kl" FROM kemiringan_lereng WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1) as lereng
    """
    # Masukin lon, lat berulang kali sesuai jumlah sub-query
    cur.execute(query, (lon, lat, lon, lat, lon, lat))
    result = cur.fetchone()
    cur.close()
    conn.close()
    return result

# ==========================================
# 4. POST /analyze (Hitung Luas dari Gambar Polygon)
# ==========================================
class PolygonInput(BaseModel):
    geometry: dict

@app.post("/analyze", tags=["Analisis Spasial"])
def analyze_polygon(data: PolygonInput):
    poly_json = json.dumps(data.geometry)
    conn = get_db()
    cur = conn.cursor()
    # Menghitung luas irisan polygon user dengan tabel kesesuaian (dalam Hektar)
    query = """
        SELECT r."suai_lahan",
               ROUND((SUM(ST_Area(ST_Intersection(r.geom, ST_GeomFromGeoJSON(%s))::geography)) / 10000)::numeric, 2) as luas_ha
        FROM kesesuaian_lahan r
        WHERE ST_Intersects(r.geom, ST_GeomFromGeoJSON(%s))
        GROUP BY r."suai_lahan";
    """
    cur.execute(query, (poly_json, poly_json))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return {"hasil_analisis": rows}

# ==========================================
# 5. GET /analysis/recommendation (Query Lahan Terbaik)
# ==========================================
@app.get("/analysis/recommendation", tags=["Analisis Spasial"])
def get_recommendation():
    conn = get_db()
    cur = conn.cursor()
    query = """
        SELECT json_build_object(
            'type', 'FeatureCollection',
            'features', COALESCE(json_agg(ST_AsGeoJSON(r.*)::json), '[]'::json)
        ) 
        FROM kesesuaian_lahan r
        JOIN pola_ruang p ON ST_Intersects(r.geom, p.geom)
        JOIN kemiringan_lereng l ON ST_Intersects(r.geom, l.geom)
        WHERE r."suai_lahan" IN ('S1', 'S2') 
          AND p.namobj = 'Kawasan Hortikultura' 
          AND l."kl" IN ('0-3%', '8-15%');
    """
    cur.execute(query)
    result = cur.fetchone()
    cur.close()
    conn.close()
    return result['json_build_object']