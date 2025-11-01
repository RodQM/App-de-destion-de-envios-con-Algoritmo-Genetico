import sqlite3

con = sqlite3.connect("envios.db")
cur = con.cursor()

cur.execute("PRAGMA table_info(paquetes)")
cols = [c[1] for c in cur.fetchall()]

if "categoria" not in cols:
    cur.execute("ALTER TABLE paquetes ADD COLUMN categoria TEXT NOT NULL DEFAULT 'Fragil'")
    con.commit()
    print("✅ Columna 'categoria' agregada correctamente")
else:
    print("✅ La columna 'categoria' ya existe")

con.close()
