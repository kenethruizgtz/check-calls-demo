"""Dashboard de cargas + llamada de seguimiento por voz en el navegador.

    uv run uvicorn app:app --port 8766
"""

import json
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from agente import base
from agente.llamada import Agente, Llamada

RAIZ = Path(__file__).resolve().parent
app = FastAPI(title="Check calls")
con = base.conectar()
llamadas: dict[str, Llamada] = {}
_agente: Agente | None = None


def agente() -> Agente:
    global _agente
    _agente = _agente or Agente()
    return _agente


def _salida(lid: str, ll: Llamada) -> dict:
    if ll.terminada and not getattr(ll, "_guardada", False):
        base.registrar(con, ll.carga["id"], ll.resultado, ll.turnos)
        ll._guardada = True
    return {"llamada": lid, "turnos": ll.turnos, "terminada": ll.terminada, "resultado": ll.resultado}


@app.get("/api/cargas")
def cargas() -> list[dict]:
    return base.tablero(con)


@app.post("/api/llamar/{carga_id}")
def llamar(carga_id: str) -> dict:
    c = base.carga(con, carga_id)
    if c is None:
        raise HTTPException(404, "No existe esa carga")
    lid = uuid.uuid4().hex[:8]
    llamadas[lid] = agente().abrir(c)
    return _salida(lid, llamadas[lid])


class Frase(BaseModel):
    texto: str


@app.post("/api/llamada/{lid}")
def hablar(lid: str, f: Frase) -> dict:
    ll = llamadas.get(lid)
    if ll is None:
        raise HTTPException(404, "Llamada no encontrada")
    return _salida(lid, agente().responder(ll, f.texto))


@app.get("/api/evaluacion")
def evaluacion() -> dict:
    p = RAIZ / "resultados" / "evaluacion.json"
    return json.loads(p.read_text()) if p.exists() else {"pendiente": True}


@app.get("/")
def inicio() -> FileResponse:
    return FileResponse(RAIZ / "static" / "index.html")
