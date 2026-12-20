# Check calls: agente de seguimiento de cargas

> [English version](README.md)

Un agente que llama al conductor de cada carga en ruta y averigua tres cosas: dónde está, a qué hora llega y si hay alguna incidencia. Lo registra en una base de datos y el dashboard muestra la última llamada de cada carga.

- **Voz.** Funciona en el navegador con la Web Speech API: el agente habla en voz alta y tú contestas por micrófono. No está conectado a telefonía real; para eso faltaría un proveedor SIP, y la lógica del agente no cambiaría.
- **El modelo solo conversa.** La decisión de escalar a un planificador la toma el código (`decidir_escalado`), con reglas que se pueden auditar:
  - el conductor no colabora o no da hora de llegada;
  - hay avería, accidente o problema de frío;
  - la carga es refrigerada y hay cualquier incidencia;
  - el retraso supera los 60 minutos.
- **Tope de turnos.** Si la llamada no se cierra en 8 turnos, se registra como fallida y se escala.

## Cómo se prueba

```bash
ant auth login                       # o define ANTHROPIC_API_KEY
uv run pytest -q                     # 7 pruebas sin red
uv run python -m evals.simulacion    # 20 llamadas contra conductores simulados
uv run uvicorn app:app --port 8766
```

En la evaluación, otro modelo hace de conductor siguiendo un guion con una situación oculta: pinchazo, frío fuera de rango, número equivocado, conductor que no quiere hablar, gallego mezclado con castellano, etc. El agente solo oye lo que el conductor dice. Después se compara lo que registró con la verdad del guion.

| Resultado (14/12/2026, claude-opus-5-5, esfuerzo low) | |
|---|---|
| Llamadas correctas en todo | 20/20 |
| Hora de llegada (±15 min) | 20/20 |
| Tipo de incidencia | 20/20 |
| Escalado correcto | 20/20 |
| Turnos del agente por llamada | 3,2 |

La primera pasada dio 19/20. El fallo estaba en mi caso de prueba: la regla escala cualquier incidencia en carga refrigerada y el agente lo hizo bien. Corregí el caso, no el agente.
