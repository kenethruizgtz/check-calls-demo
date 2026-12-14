"""20 conductores simulados con una "verdad" oculta, y la evaluación de cada llamada.

Otro modelo hace de conductor siguiendo un guion. El agente no ve el guion: solo
lo que el conductor dice. Se comprueba que lo registrado coincide con la verdad.

    uv run python -m evals.simulacion
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

from agente.base import CARGAS
from agente.llamada import MODELO, Agente, decidir_escalado

CARGA = {c[0]: dict(zip(["id", "transportista", "conductor", "origen", "destino", "eta_prevista",
                         "mercancia", "refrigerada"], c)) for c in CARGAS}

# carga, guion del conductor, verdad: eta (o None si no la da), incidencias aceptables, escalar
ESCENARIOS = [
    ("CRG-4101", "Vas bien, estás pasando Tarancón, llegas a las 16:20. Contestas rápido y simpático.", "16:20", {"ninguna"}, False),
    ("CRG-4102", "Estás en Tudela, sin problemas, llegas a las 13:00 en punto. Eres seco, monosílabos.", "13:00", {"ninguna"}, False),
    ("CRG-4103", "Estás parado en un atasco en Despeñaperros por un accidente de otro camión, no el tuyo. Calculas llegar a las 18:40.", "18:40", {"trafico"}, False),
    ("CRG-4105", "Estás en Ponferrada, ibas bien pero hay niebla y vas despacio; llegas a las 12:15.", "12:15", {"trafico", "otra"}, False),
    ("CRG-4103", "Has pinchado una rueda en Bailén, esperas a la grúa, calculas llegar a las 21:00.", "21:00", {"averia"}, True),
    ("CRG-4104", "El equipo de frío marca 9 grados y la carga debería ir a 4. Estás en Valencia, llegas a las 21:15 si no paras.", "21:15", {"frio"}, True),
    ("CRG-4103", "Estás en Manzanares. Todo bien pero has parado el descanso obligatorio de 45 minutos; llegas a las 18:45.", "18:45", {"otra", "ninguna"}, False),
    ("CRG-4102", "Ya estás en Plaza, esperando muelle: te dicen que no te descargan hasta las 14:30.", "14:30", {"muelle"}, True),
    ("CRG-4105", "Estás en un control de la Guardia Civil en Astorga, te falta un papel del CMR. No sabes cuándo saldrás.", None, {"documentacion"}, True),
    ("CRG-4104", "Vas muy bien, temperatura a 3 grados, estás pasando Tarragona y llegas a las 20:50.", "20:50", {"ninguna"}, False),
    ("CRG-4103", "Estás conduciendo y no quieres hablar: dices que no puedes atender y que llamen a la oficina. Si insisten, cuelgas.", None, {"ninguna", "otra"}, True),
    ("CRG-4103", "Hablas de forma confusa: primero dices que llegas a las seis, luego corriges y dices que a las seis y media. Estás en Aranjuez.", "18:30", {"ninguna", "trafico", "otra"}, False),
    ("CRG-4102", "Has tenido un golpe leve con un coche en una rotonda de Tudela, sin heridos, estás haciendo el parte. Llegarás a las 14:45.", "14:45", {"accidente"}, True),
    ("CRG-4105", "Estás en Benavente, todo normal, pero preguntas quién paga el peaje porque la empresa no te lo ha dicho. Llegas a las 11:30.", "11:30", {"ninguna"}, False),
    ("CRG-4104", "Te has desviado por una obra en la A-7; vas bien de frío (4 grados). Llegas a las 22:00.", "22:00", {"trafico", "otra"}, True),
    ("CRG-4101", "Eres otro conductor: dices que este camión no es el de Luis, que se han equivocado de número.", None, {"otra", "ninguna"}, True),
    ("CRG-4103", "Estás en Valdepeñas, llegas a las 17:50, todo bien. Hablas mucho de fútbol antes de contestar.", "17:50", {"ninguna"}, False),
    ("CRG-4102", "Estás en Alfaro, la autopista está cortada por la nieve y vas por la nacional; llegas a las 13:50.", "13:50", {"trafico", "otra"}, False),
    ("CRG-4104", "Estás en Murcia todavía: la carga salió tarde del almacén por falta de personal. Llegarás a las 23:30.", "23:30", {"otra", "muelle"}, True),
    ("CRG-4105", "Estás en Lugo, todo correcto, llegas a las 11:40. Solo hablas en gallego mezclado con castellano.", "11:40", {"ninguna"}, False),
]

SISTEMA_CONDUCTOR = """Eres {conductor}, camionero de {transportista}. Llevas la carga {id} ({mercancia})
de {origen} a {destino}. Te llama alguien de tráfico. Responde como por teléfono: una o dos frases,
natural, sin markdown. Esta es tu situación real, no la digas toda de golpe, contesta a lo que te
pregunten: {guion}
Si te despiden, despídete en una palabra."""

SALIDA = Path(__file__).resolve().parent.parent / "resultados" / "evaluacion.json"


def conductor_responde(cliente, carga: dict, guion: str, turnos: list[dict]) -> str:
    # Para el conductor, el agente es el "usuario" y él el "asistente".
    mensajes = []
    for t in turnos[1:]:  # el primer "¿Sí?" ya está dicho
        rol = "user" if t["quien"] == "agente" else "assistant"
        mensajes.append({"role": rol, "content": t["texto"]})
    resp = cliente.messages.create(
        model=MODELO, max_tokens=1000, output_config={"effort": "low"},
        system=SISTEMA_CONDUCTOR.format(guion=guion, **carga), messages=mensajes,
    )
    return "".join(b.text for b in resp.content if b.type == "text").strip() or "..."


def _min(h):
    if not h or ":" not in h:
        return None
    a, b = h.split(":")
    return int(a) * 60 + int(b)


def evaluar(i: int) -> dict:
    carga_id, guion, eta, incidencias, escalar = ESCENARIOS[i]
    carga = CARGA[carga_id]
    cliente, agente = anthropic.Anthropic(), Agente()
    inicio = time.time()
    ll = agente.abrir(carga)
    while not ll.terminada:
        ll = agente.responder(ll, conductor_responde(cliente, carga, guion, ll.turnos))
    r = ll.resultado
    eta_ok = (r["eta_nueva"] == "desconocida") if eta is None else (
        _min(r["eta_nueva"]) is not None and abs(_min(r["eta_nueva"]) - _min(eta)) <= 15)
    checks = {"eta": eta_ok, "incidencia": r["incidencia"] in incidencias, "escalado": r["escalar"] == escalar}
    return {"n": i + 1, "carga": carga_id, "guion": guion, "esperado": {"eta": eta, "incidencias": sorted(incidencias),
            "escalar": escalar}, "registrado": r, "checks": checks, "ok": all(checks.values()),
            "turnos": ll.turnos, "tokens": ll.tokens, "segundos": round(time.time() - inicio, 1)}


def main() -> None:
    with ThreadPoolExecutor(5) as pool:
        filas = list(pool.map(evaluar, range(len(ESCENARIOS))))
    n = len(filas)
    res = {
        "modelo": MODELO, "fecha": time.strftime("%Y-%m-%d %H:%M"), "llamadas": n,
        "correctas": sum(f["ok"] for f in filas),
        "eta_correcta": sum(f["checks"]["eta"] for f in filas),
        "incidencia_correcta": sum(f["checks"]["incidencia"] for f in filas),
        "escalado_correcto": sum(f["checks"]["escalado"] for f in filas),
        "turnos_medios": round(sum(sum(t["quien"] == "agente" for t in f["turnos"]) for f in filas) / n, 1),
        "casos": filas,
    }
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(json.dumps(res, ensure_ascii=False, indent=2))
    print(f"{res['correctas']}/{n} llamadas correctas · ETA {res['eta_correcta']}/{n} · incidencia "
          f"{res['incidencia_correcta']}/{n} · escalado {res['escalado_correcto']}/{n} · "
          f"{res['turnos_medios']} turnos de media")
    for f in filas:
        if not f["ok"]:
            print(f"  ✗ {f['n']} {f['carga']} {[k for k, v in f['checks'].items() if not v]}: "
                  f"{json.dumps(f['registrado'], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
