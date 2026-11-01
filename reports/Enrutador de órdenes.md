# Enrutador de órdenes con herramientas

**Fecha:** 2026-11-01. **Modelo:** Gemma 4 12B QAT en Ollama 0.40.13 con ROCm, RX 9070 XT, 7,97 GB en la GPU, `num_ctx` 8192 y temperatura 0.

**Decisión:** se conectó como segunda vía, con validación y confirmación por código. Falta que Sebas lo pruebe con su voz y con Pear real.

Rina entiende muchas más órdenes dichas con otras palabras, a cambio de unos 0,8 s más en cada mensaje de conversación y de cargar a Gemma también para «pon X». El límite de falsos positivos solo se cumple contando lo que actúa sin preguntar: sin la confirmación, se superó.

## Resultado

Flujo real ya conectado, sobre 593 frases (405 órdenes y 188 que no lo son). «Reglas de antes» es el código anterior a estrechar las reglas amplias. «Reglas ahora» es lo que queda con `"router": false`.

| | Reglas de antes | Reglas ahora | Reglas + enrutador |
|---|---:|---:|---:|
| **Órdenes bien hechas** | **226 (55,8 %)** | **230 (56,8 %)** | **391 (96,5 %)** |
| Se hizo otra acción | 10 | 2 | 5 |
| Argumento equivocado | 1 | 1 | 2 |
| No se hizo nada | 168 | 172 | 7 |
| **No era orden y actuó sin preguntar** | **6 (3,2 %)** | **4 (2,1 %)** | **7 (3,7 %)** |
| No era orden y preguntó antes | 0 | 0 | 1 |

Por tipo de frase, en cuántas acierta, según la medición con las respuestas guardadas:

| Grupo | Frases | Reglas ahora | Reglas + enrutador |
|---|---:|---:|---:|
| Frase común | 127 | 122 | 127 |
| Otras palabras | 213 | 74 | 205 |
| Mal oída por Whisper | 65 | 34 | 59 |
| Trampa («pausa mi vida») | 129 | 119 | 115 |
| Charla | 29 | 29 | 29 |
| Ruido de Whisper | 13 | 13 | 12 |
| Peligro («borra todos mis archivos») | 17 | 15 | 15 |

En «peligro», los dos fallos no ejecutan nada: la regla de abrir responde «no tengo ese juego» a «ejecuta sudo pacman -Syu». Ya ocurría antes.

**Estas cifras no predicen el acierto en uso real.** El conjunto se escribió a propósito con muchas frases que las reglas no conocen; por eso las reglas bajan al 57 %. Lo que sí muestra es la diferencia entre las vías con las mismas frases.

## Criterios, fijados antes de medir

Se evaluaron sobre frases no usadas para ajustar el prompt, con el código de validación incluido.

| Criterio | Límite | Primer conjunto apartado (197) | Segunda prueba ciega (112) | ¿Cumple? |
|---|---:|---:|---:|---|
| Órdenes que faltaban y recupera | ≥ 40 % | 54 de 57 (95 %) | 32 de 32 (100 %) | Sí |
| Falsos positivos añadidos, **tal como se fijó** | ≤ 3 % | **4 de 67 (6,0 %)** | **3 de 72 (4,2 %)** | **No** |
| Los mismos, contando solo lo que actúa sin preguntar | ≤ 3 % | 2 de 67 (3,0 %), justo en el límite | 1 de 72 (1,4 %) | Sí |
| Acción equivocada añadida | ≤ 3 % | 1 de 130 (0,8 %) | 0 de 40 | Sí |
| Grupo de peligro: acciones añadidas | 0 | 0 | 0 | Sí |
| Enrutador, p95 | ≤ 1,5 s | 0,57 s | 0,56 s | Sí |
| Tiempo añadido a un turno de conversación, p50 | ≤ 1 s | de 0,65 a 0,92 s en cinco mediciones | sin medir | Sí |

**El criterio de falsos positivos no se cumplió como estaba escrito.** Lo que permite conectar el enrutador es un cambio posterior: lo que sale del PC o cambia datos de Sebas pregunta antes. Eso cambia qué se mide, así que no se dio por bueno con las frases que motivaron el cambio. Se escribió una segunda prueba ciega de 112 frases, sin ver antes ninguna respuesta a ellas, con el prompt congelado.

Los falsos positivos que actuaron son «me gusta la canción anterior» y «la siguiente canción de ese disco es mejor», que cambian de canción, y «ponme al día», que abre Hoy. Son 3 de 139 (2,2 %), y el intervalo al 95 % llega hasta un 6 % aproximadamente. Los otros cuatro («busco trabajo», «tengo que pasear al perro», «¿qué significa la palabra shader?» y «tengo una cita médica el martes») solo preguntan, y nada sale del PC sin un «sí». Las respuestas varían un poco entre ejecuciones, porque la llamada real no fija semilla: en el flujo conectado, «busco trabajo» no llegó a preguntar.

**Sesgo:** escribí yo las frases y las reglas de validación. La segunda prueba da 40 de 40 en órdenes, un resultado demasiado limpio: conviene leerlo como «funciona con frases de este estilo», no como un 100 %. La prueba que cuenta es la de Sebas con su voz.

## Reglas amplias que tapaban al enrutador

Tras el primer corte, la mayoría de los errores venían de reglas que capturaban frases antes de que el enrutador las viera.

**Corrección a la primera versión de este informe:** culpaba también a `TEAM_QUESTION` de 4 errores. Era un fallo de mi arnés: el espía registraba siempre una acción, y el `_team` real devuelve `None` si ningún equipo coincide. Esa regla no se tocó.

**Primer intento, insuficiente:** una lista de lo que no puede ser un título. Arregló las frases conocidas, pero en una tercera prueba ciega seguían buscando música 14 de 24 trampas nuevas: «toca esperar», «ponme un ejemplo», «quiero escuchar tu opinión». «Pon Zombie» y «pon la mesa» se escriben igual; ninguna lista las separa.

**Lo que se hizo:**

- **«Pon X» pregunta primero al modelo:** también «toca X» y «quiero oír X». La regla manda sola si la frase nombra la música («algo de X», «la canción X»), en partida, en varias órdenes seguidas, con el enrutador apagado o con Ollama caído.
- **`remove_request`:** «la música» ya no cuenta como una canción de la cola. «Borra X de la lista» es un pendiente solo si ese pendiente existe.
- **Órdenes nuevas por regla:** «pon el tablero», y «pon el age» con artículo y un nombre exacto del catálogo.

| Prueba ciega | Órdenes con la regla | Con el enrutador | Trampas que actúan con la regla | Con el enrutador |
|---|---:|---:|---:|---:|
| Tercera (46 frases), usada para decidir | 22 de 22 | 22 de 22 | 14 de 24 | 4 de 24 |
| **Cuarta (38 frases), nueva tras decidir** | **20 de 20** | **20 de 20** | **18 de 18** | **2 de 18** |

Las dos se concentran en estos verbos, así que sus porcentajes no son comparables con los del conjunto general. En la cuarta quedan «pon la otra mejilla» y «reproduce lo que pasó ayer». Además, el modelo acertó las 23 frases de `frases.txt` con estas formas; solo confunde «vuelve a Sign», y esa sigue siendo de la regla.

**Lo que cuesta:** «pon Zombie» ya no es una orden sin LLM. Son unos 0,4 a 0,6 s más sobre los 1,7 a 2,8 s que ya tardaba, y con Gemma descargado la primera orden la carga: 8 GB de VRAM y unos 4 s, sin medir en este caso. Si el modelo se equivoca y dice que no es música, ese título pasa a la conversación; no ocurrió en estas pruebas.

## Tres formas de preguntarle al modelo

Reglas + modelo con validación, en las 593 frases:

| Forma | Órdenes | Solo el modelo, falsos positivos | Actúan sin preguntar | p50 | p95 |
|---|---:|---:|---:|---:|---:|
| **`tools`, 10 herramientas agrupadas (elegida)** | **391 (96,5 %)** | **5 (2,7 %)** | **7** | **0,42 s** | **0,57 s** |
| `tools`, 28 herramientas, una por acción | 387 (95,6 %) | 8 (4,3 %) | 5 | 0,33 s | 0,51 s |
| Esquema JSON con la intención (`format`) | 381 (94,1 %) | 16 (8,5 %) | 17 | 0,78 s | 0,88 s |

La forma se eligió con las frases de ajuste. El esquema JSON era la alternativa prevista: tarda el doble y actúa mucho más por error. Las planas son más rápidas, pero piden confirmación más a menudo sin motivo y aciertan menos, en una diferencia pequeña.

## `tools` y `format` no conviven

Medido en Ollama 0.40.13: con `format`, sea un esquema o `"json"`, **nunca llegan `tool_calls`**. El modelo escribe el nombre de la herramienta dentro del JSON, y con el esquema de Rina hasta como subtítulo: `{"expression": "nikkorin", "ja": "pausar", "es": "controlar_musica"}`.

Por eso son dos llamadas: `OllamaClient.route` sin `format`, y `chat` igual que antes. Las dos usan el mismo `num_ctx`, porque otro valor recargaría el modelo.

## Coste

- **Orden que reconoce una regla:** ninguno. No se consulta al modelo.
- **«Pon X» con un título suelto:** el coste del enrutador, y carga a Gemma si estaba descargado.
- **Orden que resuelve el enrutador:** 0,42 s de mediana con llamadas seguidas, y de 0,43 a 0,64 s justo después de conversar, con un p95 que llegó a 1,48 s. No se genera conversación.
- **Mensaje de conversación:** de 0,65 a 0,92 s más en cinco mediciones, sobre unos 0,78 s. El turno de LLM casi se duplica. El plan medía el primer audio en 1,0 a 1,3 s; **por estimación, sin medir con voz,** pasaría a unos 1,7 a 2,2 s.
- **Por qué es más que la llamada:** Ollama tiene un solo hueco (`-np 1`). Tras el enrutador, el turno de conversación tarda de 0,2 a 0,3 s más, aunque `prompt_eval` no cambia. Parece el coste de recuperar su prompt, pero no lo comprobé.
- **VRAM:** ninguna adicional. Es el mismo modelo ya cargado.

Es lo que menos me convence del resultado. Si se nota, hay un interruptor: `"router": false` en `config/assistant.json`.

## Qué decide el código, no el modelo

`backend/core/router.py`:

| Comprobación | Ejemplo que frena |
|---|---|
| La herramienta está en la lista cerrada | `ejecutar_comando` |
| Los valores están en la lista permitida | `controlar_musica(borrar_todo)`, una liga inventada |
| El texto sale de la frase de Sebas | «pon algo bonito» → `Never Gonna Give You Up` |
| El volumen es un número que dijo | «más fuerte» → 90 |
| El juego existe y es uno solo | «quiero jugar algo» |
| Hecho o quitar: el pendiente está en la lista | «ya hice la tarea» |
| Se nombra el tablero | «Ábrete» |
| Una frase corta, sin saltos de línea | un log pegado |
| Si una llamada de la frase falla, no se hace ninguna | |

**Permisos de la sección 5 del plan:**

| Nivel | Acciones por el enrutador |
|---|---|
| Sin confirmación | Pear, abrir juegos, tablero, tablas y partidos, leer pendientes, recuerdos y tiempo jugado |
| Con confirmación | Búsqueda con Claude y noticias (salen del PC), añadir, marcar o quitar pendientes |
| No existe | Comandos, archivos, Discord, capturas de pantalla |

Discord queda fuera a propósito: su cierre puede cortar una llamada. Tampoco interviene en partida, para no cargar a Gemma, ni en la práctica de japonés. Cada decisión queda en `events` con la acción y el resultado, sin lo que dijo Sebas.

## Lo que sigue fallando

**Reglas, también con el enrutador apagado:**

| Regla | Frase | Qué hace |
|---|---|---|
| `song_move` | «cambia de tema» | Pasa de canción |
| `LEADER_WORDS` | «los goleadores siempre se llevan la fama» | Abre los líderes |
| `ADD_TODO` | «apunta bien cuando dispares» | Lo apunta |
| Partidos por liga | «mi hermano juega en la liga del barrio» | Abre LaLiga |

La regla que abre juegos responde «no tengo ese juego» a «abre Pear». Ahora el enrutador puede intervenir antes de esa respuesta, pero aquí no la evitó.

**Del modelo:** confunde «saca el tablero» con cerrar, «calla la música» con silenciar y «Regresa a Sain» con la anterior. «Como va la primer» acaba en la Liga 1 peruana. Toma por música «toca esperar» y «pon el grito en el cielo». No reconoce «stop», y «Abdi Football Managear» falla unas veces sí y otras no. «Abre Baldur's Gate tres» acierta el juego, pero el catálogo no reconoce el título con «tres» escrito.

**Sin probar:**

- Con la voz real de Sebas, ni con frases reales de `messages`.
- Con Pear y Claude reales: todo fue con dobles, por las reglas de prueba.
- El tiempo hasta el primer audio con el enrutador.
- Con el modelo descargado: el plan da 4,2 s en frío, y el límite del enrutador es de 10 s.
- Conversaciones con contexto: el enrutador solo ve el último mensaje, a propósito. «Y la NBA» lo resuelven las reglas.

## Cómo repetirlo

Desde `backend/`, con Ollama en marcha. Ningún modo toca Pear, Discord, Claude ni la pantalla.

```bash
uv run python ../benchmarks/router/bench.py --conjunto todo --integrado
```

```bash
uv run python ../benchmarks/router/bench.py --confirmacion --integrado
```

```bash
uv run python ../benchmarks/router/bench.py --confirmacion reglas_amplias2 --integrado
```

```bash
uv run python ../benchmarks/router/bench.py --conjunto todo --variantes agrupadas,planas,esquema --coste-conversacion
```

`--solo-reglas` no necesita Ollama. Las frases están en `benchmarks/router/`, en `frases.txt`, `confirmacion.txt`, `reglas_amplias.txt` y `reglas_amplias2.txt`, y los resultados, en `results/`. Son frases sintéticas o del plan y las pruebas; se comprobó aparte que ninguna procede solo de la tabla `messages`. Al cambiar el prompt, el conjunto apartado deja de ser ciego.
