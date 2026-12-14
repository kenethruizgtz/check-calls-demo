"""Agente que hace la "check call" a un transportista.

La llamada tiene un objetivo cerrado: ubicación, hora de llegada e incidencias.
El agente habla; cuando tiene los datos, llama a `registrar_resultado` y cuelga.
Las reglas de escalado (incidencia en carga refrigerada, retraso > 60 min,
transportista que no colabora) se aplican en código al registrar, no se dejan
al criterio del modelo.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable

import anthropic

MODELO = os.environ.get("MODELO", "claude-opus-5-5")
MAX_TURNOS = 8

INCIDENCIAS = ["ninguna", "trafico", "averia", "accidente", "frio", "documentacion", "muelle", "otra"]

HERRAMIENTA = {
    "name": "registrar_resultado",
    "description": "Guarda el resultado de la llamada y la termina. Llámala en cuanto sepas la "
    "ubicación, la nueva hora de llegada y si hay incidencia, o si el transportista no puede o "
    "no quiere dar los datos.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "ubicacion": {"type": "string", "description": "Dónde está el camión, tal como lo dijo. 'desconocida' si no lo dijo."},
            "eta_nueva": {"type": "string", "description": "Hora de llegada HH:MM. 'desconocida' si no la dio."},
            "incidencia": {"type": "string", "enum": INCIDENCIAS},
            "detalle": {"type": "string", "description": "Una frase con lo relevante para el planificador."},
            "colabora": {"type": "boolean", "description": "false si el transportista no quiso o no pudo dar los datos."},
        },
        "required": ["ubicacion", "eta_nueva", "incidencia", "detalle", "colabora"],
        "additionalProperties": False,
    },
}

SISTEMA = """Eres Lucía, del equipo de tráfico de un operador logístico. Llamas por teléfono a un
conductor para el seguimiento de una carga. Hablas en español de España, natural y breve, como una
llamada real: frases cortas, una pregunta cada vez, nada de listas ni markdown (esto se lee en voz alta).

Datos de la carga:
- Carga {id}: {mercancia}, de {origen} a {destino}. Conductor: {conductor} ({transportista}).
- Llegada prevista: {eta_prevista}.{frio}

Objetivo: saber dónde está, a qué hora llega y si hay alguna incidencia. Si hay retraso, pregunta
el motivo. Si es carga refrigerada y hay problema, pregunta la temperatura actual. En cuanto tengas
los datos (o veas que no te los van a dar), despídete en una frase y llama a registrar_resultado.
No inventes datos que el conductor no haya dicho. No prometas nada sobre penalizaciones."""


def _minutos(hhmm: str) -> int | None:
    try:
        h, m = hhmm.split(":")
        return int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None


def decidir_escalado(carga: dict, r: dict) -> tuple[int | None, bool]:
    """Reglas de negocio auditables: devuelve (retraso en minutos, escalar)."""
    prevista, nueva = _minutos(carga["eta_prevista"]), _minutos(r["eta_nueva"])
    retraso = None if prevista is None or nueva is None else nueva - prevista
    escalar = (
        not r["colabora"]
        or r["incidencia"] in ("averia", "accidente", "frio")
        or (bool(carga["refrigerada"]) and r["incidencia"] != "ninguna")
        or (retraso is not None and retraso > 60)
        or r["eta_nueva"] == "desconocida"
    )
    return retraso, escalar


@dataclass
class Llamada:
    carga: dict
    turnos: list[dict] = field(default_factory=list)  # transcripción legible
    mensajes: list[dict] = field(default_factory=list)  # lo que ve el modelo
    resultado: dict | None = None
    tokens: int = 0

    @property
    def terminada(self) -> bool:
        return self.resultado is not None


class Agente:
    def __init__(self, llamar: Callable[..., Any] | None = None):
        if llamar is None:
            cliente = anthropic.Anthropic()

            def llamar(**kw: Any) -> Any:
                return cliente.beta.messages.create(
                    model=MODELO, betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw
                )

        self._llamar = llamar

    def _sistema(self, c: dict) -> str:
        frio = "\n- Carga refrigerada: hay que vigilar la temperatura." if c["refrigerada"] else ""
        return SISTEMA.format(frio=frio, **c)

    def _pedir(self, ll: Llamada) -> Any:
        resp = self._llamar(
            max_tokens=2000,
            system=self._sistema(ll.carga),
            tools=[HERRAMIENTA],
            messages=ll.mensajes,
            output_config={"effort": "low"},
        )
        uso = getattr(resp, "usage", None)
        ll.tokens += (getattr(uso, "input_tokens", 0) or 0) + (getattr(uso, "output_tokens", 0) or 0)
        return resp

    def abrir(self, carga: dict) -> Llamada:
        """El agente habla primero, como en una llamada saliente."""
        ll = Llamada(carga)
        ll.mensajes.append({"role": "user", "content": "(El conductor descuelga el teléfono.) ¿Sí?"})
        ll.turnos.append({"quien": "conductor", "texto": "¿Sí?"})
        return self._turno_agente(ll)

    def responder(self, ll: Llamada, texto: str) -> Llamada:
        if ll.terminada:
            return ll
        ll.mensajes.append({"role": "user", "content": texto})
        ll.turnos.append({"quien": "conductor", "texto": texto})
        if sum(t["quien"] == "agente" for t in ll.turnos) >= MAX_TURNOS:
            return self._cerrar_por_tope(ll)
        return self._turno_agente(ll)

    def _turno_agente(self, ll: Llamada) -> Llamada:
        resp = self._pedir(ll)
        if resp.stop_reason == "refusal":
            return self._cerrar_por_tope(ll)
        ll.mensajes.append({"role": "assistant", "content": resp.content})
        texto = " ".join(
            b.text for b in resp.content if getattr(b, "type", None) == "text" and b.text.strip()
        ).strip()
        if texto:
            ll.turnos.append({"quien": "agente", "texto": texto})
        uso = next((b for b in resp.content if getattr(b, "type", None) == "tool_use"), None)
        if uso is not None:
            self._registrar(ll, dict(uso.input))
            ll.mensajes.append(
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": uso.id, "content": "registrado"}]}
            )
        return ll

    def _registrar(self, ll: Llamada, r: dict) -> None:
        retraso, escalar = decidir_escalado(ll.carga, r)
        ll.resultado = {**r, "retraso_min": retraso, "escalar": escalar}

    def _cerrar_por_tope(self, ll: Llamada) -> Llamada:
        ll.turnos.append({"quien": "agente", "texto": "Perdona, te llamo en un rato. ¡Gracias!"})
        self._registrar(ll, {"ubicacion": "desconocida", "eta_nueva": "desconocida", "incidencia": "otra",
                             "detalle": "La llamada no se cerró en el número máximo de turnos.", "colabora": False})
        return ll
