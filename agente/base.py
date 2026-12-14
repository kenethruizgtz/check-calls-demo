"""Cargas en ruta y registro de llamadas, en SQLite.

En un despliegue real las cargas vendrían del TMS del cliente.
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

RUTA = Path(__file__).resolve().parent.parent / "datos.db"

CARGAS = [
    # id, transportista, conductor, origen, destino, eta_prevista, mercancía, temperatura controlada
    ("CRG-4101", "Transportes Hnos. Ibáñez", "Luis", "Valencia", "Madrid (Coslada)", "16:30", "fruta", True),
    ("CRG-4102", "LogiNorte", "Marta", "Bilbao", "Zaragoza (Plaza)", "13:00", "piezas de automoción", False),
    ("CRG-4103", "Trans Sur Andalucía", "Paco", "Sevilla", "Madrid (Getafe)", "18:00", "electrodomésticos", False),
    ("CRG-4104", "Frío Levante", "Andrea", "Murcia", "Barcelona (Zona Franca)", "21:15", "lácteos", True),
    ("CRG-4105", "Galicia Cargo", "Xosé", "Vigo", "León", "11:45", "conservas", False),
]

ESQUEMA = """
create table if not exists cargas (
  id text primary key, transportista text, conductor text, origen text, destino text,
  eta_prevista text, mercancia text, refrigerada integer
);
create table if not exists llamadas (
  id integer primary key autoincrement, carga text, momento text, ubicacion text,
  eta_nueva text, retraso_min integer, incidencia text, detalle text,
  escalar integer, transcripcion text
);
"""


def conectar(ruta: Path | str = RUTA) -> sqlite3.Connection:
    con = sqlite3.connect(ruta, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    if con.execute("select count(*) from cargas").fetchone()[0] == 0:
        con.executemany("insert into cargas values (?,?,?,?,?,?,?,?)", CARGAS)
        con.commit()
    return con


def carga(con: sqlite3.Connection, carga_id: str) -> dict | None:
    fila = con.execute("select * from cargas where id = ?", (carga_id.upper(),)).fetchone()
    return dict(fila) if fila else None


def registrar(con: sqlite3.Connection, carga_id: str, r: dict, transcripcion: list[dict]) -> int:
    cur = con.execute(
        "insert into llamadas (carga, momento, ubicacion, eta_nueva, retraso_min, incidencia, "
        "detalle, escalar, transcripcion) values (?,?,?,?,?,?,?,?,?)",
        (
            carga_id, datetime.now().isoformat(timespec="seconds"), r["ubicacion"], r["eta_nueva"],
            r["retraso_min"], r["incidencia"], r["detalle"], int(r["escalar"]),
            json.dumps(transcripcion, ensure_ascii=False),
        ),
    )
    con.commit()
    return cur.lastrowid


def tablero(con: sqlite3.Connection) -> list[dict]:
    """Última llamada de cada carga, para el dashboard."""
    filas = con.execute(
        """select c.*, l.momento, l.ubicacion, l.eta_nueva, l.retraso_min, l.incidencia,
                  l.detalle, l.escalar
           from cargas c left join llamadas l on l.id = (
             select max(id) from llamadas where carga = c.id)
           order by c.id"""
    ).fetchall()
    return [dict(f) for f in filas]
