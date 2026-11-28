"""pipeline_corregido.py — Pipeline de ventas de SaludAndina (versión corregida)."""
import glob
import os

import duckdb
import pandas as pd

RAW = "SaludAndina/raw/ventas_2025_*.csv"
PRODUCTOS = "SaludAndina/productos.csv"
DB = "saludandina.duckdb"
COLUMNAS = ["ticket_id", "fecha", "cod_sucursal", "cod_producto", "cantidad",
            "precio_unitario", "descuento_pct", "canal", "metodo_pago"]


def leer_archivo(ruta):
    """Lee un CSV detectando separador y decimal, y normaliza los nombres de columnas."""
    with open(ruta, encoding="utf-8") as f:
        primera_linea = f.readline()
    sep = ";" if primera_linea.count(";") > primera_linea.count(",") else ","
    decimal = "," if sep == ";" else "."
    d = pd.read_csv(ruta, sep=sep, decimal=decimal)
    d.columns = d.columns.str.strip().str.lower()          # Cod_Producto -> cod_producto
    assert list(d.columns) == COLUMNAS, f"{ruta}: columnas inesperadas {list(d.columns)}"
    d["mes_archivo"] = int(os.path.basename(ruta)[-6:-4])   # solo para validar
    return d


def parsear_fecha(s):
    """Acepta AAAA-MM-DD y DD/MM/AAAA, cada una con su formato exacto (sin adivinar)."""
    s = s.str.strip()
    iso = pd.to_datetime(s, format="%Y-%m-%d", errors="coerce")
    latino = pd.to_datetime(s, format="%d/%m/%Y", errors="coerce")
    return iso.fillna(latino)


def main():
    # 1. EXTRAER
    archivos = sorted(glob.glob(RAW))
    assert len(archivos) == 12, f"Se esperaban 12 archivos y hay {len(archivos)}"
    df = pd.concat([leer_archivo(a) for a in archivos], ignore_index=True)
    n_leidas = len(df)

    # 2. TRANSFORMAR
    df["fecha"] = parsear_fecha(df["fecha"])
    assert df["fecha"].notna().all(), "Hay fechas que no se pudieron leer"
    assert (df["fecha"].dt.month == df["mes_archivo"]).all(), "Hay fechas en el mes equivocado"

    df["cod_producto"] = df["cod_producto"].str.strip().str.upper()   # ' p042 ' -> 'P042'

    df = df.dropna(subset=["precio_unitario"])
    df = df[df["cantidad"] > 0]
    df = df.drop(columns="mes_archivo").drop_duplicates().reset_index(drop=True)
    n_limpias = len(df)

    productos = pd.read_csv(PRODUCTOS)[["cod_producto", "categoria"]]
    df = df.merge(productos, on="cod_producto", how="left", validate="many_to_one")
    assert df["categoria"].notna().all(), "Hay productos que no existen en el catálogo"
    assert len(df) == n_limpias, "El merge cambió el número de filas"

    df["venta_neta"] = df["cantidad"] * df["precio_unitario"] * (1 - df["descuento_pct"] / 100)

    # 3. CARGAR (CREATE OR REPLACE: correrlo 2 veces da lo mismo)
    con = duckdb.connect(DB)
    con.register("df_final", df)
    con.execute("CREATE OR REPLACE TABLE ventas_limpias AS SELECT * FROM df_final")

    n = con.execute("SELECT COUNT(*) FROM ventas_limpias").fetchone()[0]
    assert 97_200 <= n <= 97_300, f"Filas fuera de rango: {n:,}"
    meses = con.execute(
        "SELECT month(fecha) AS mes, COUNT(*) AS filas FROM ventas_limpias GROUP BY 1 ORDER BY 1"
    ).df()
    assert len(meses) == 12, "Faltan meses en ventas_limpias"
    print(f"Leídas: {n_leidas:,} | después de limpiar: {n_limpias:,}")
    print(meses.to_string(index=False))
    print(f"✅ Pipeline terminado: {n:,} filas en ventas_limpias")


if __name__ == "__main__":
    main()
