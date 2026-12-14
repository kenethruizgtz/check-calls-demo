from types import SimpleNamespace as NS

from agente import base
from agente.llamada import MAX_TURNOS, Agente, decidir_escalado

CARGA = {"id": "CRG-4101", "transportista": "T", "conductor": "Luis", "origen": "Valencia",
         "destino": "Madrid", "eta_prevista": "16:30", "mercancia": "fruta", "refrigerada": 1}
SECA = {**CARGA, "refrigerada": 0}


def r(**kw):
    return {"ubicacion": "x", "eta_nueva": "16:30", "incidencia": "ninguna", "detalle": "", "colabora": True, **kw}


def texto(t):
    return NS(content=[NS(type="text", text=t)], stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1))


def registra(**kw):
    return NS(content=[NS(type="text", text="Gracias, Luis."),
                       NS(type="tool_use", id="t1", name="registrar_resultado", input=r(**kw))],
              stop_reason="tool_use", usage=NS(input_tokens=1, output_tokens=1))


def guion(*resps):
    pila = list(resps)
    return Agente(llamar=lambda **kw: pila.pop(0))


def test_sin_incidencia_no_escala():
    assert decidir_escalado(SECA, r(eta_nueva="17:00")) == (30, False)


def test_retraso_largo_escala():
    assert decidir_escalado(SECA, r(eta_nueva="17:45")) == (75, True)


def test_cualquier_incidencia_en_refrigerada_escala():
    assert decidir_escalado(CARGA, r(incidencia="trafico"))[1]


def test_no_colabora_o_sin_hora_escala():
    assert decidir_escalado(SECA, r(colabora=False))[1]
    assert decidir_escalado(SECA, r(eta_nueva="desconocida")) == (None, True)


def test_llamada_completa():
    a = guion(texto("Hola Luis, soy Lucía de tráfico. ¿Dónde andas?"), registra(eta_nueva="16:20"))
    ll = a.abrir(CARGA)
    assert ll.turnos[-1]["quien"] == "agente" and not ll.terminada
    ll = a.responder(ll, "En Tarancón, llego a las cuatro y veinte")
    assert ll.terminada and ll.resultado["retraso_min"] == -10 and not ll.resultado["escalar"]


def test_tope_de_turnos_cierra_y_escala():
    a = guion(*[texto("¿Y a qué hora llegas?") for _ in range(MAX_TURNOS + 1)])
    ll = a.abrir(CARGA)
    while not ll.terminada:
        ll = a.responder(ll, "Bueno, ya veremos")
    assert ll.resultado["escalar"] and ll.resultado["eta_nueva"] == "desconocida"


def test_base_de_datos(tmp_path):
    con = base.conectar(tmp_path / "t.db")
    assert len(base.tablero(con)) == 5
    base.registrar(con, "CRG-4101", {**r(), "retraso_min": 0, "escalar": False}, [])
    fila = next(f for f in base.tablero(con) if f["id"] == "CRG-4101")
    assert fila["incidencia"] == "ninguna" and fila["momento"]
