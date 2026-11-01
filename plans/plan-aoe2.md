# Rina — Sección de Age of Empires II

Parte de la hoja de ruta de [plan-rina.md](plan-rina.md). Es solo análisis: Rina consulta datos públicos y lee archivos del juego. No modifica el juego, no instala mods y no interviene en la partida.

**Estado:** construida el 2026-10-31. Probada con la API real y tu perfil (42 partidas), con los archivos reales del juego y con el tablero real en el navegador. **Falta** verla dentro de la app Electron y que Sebas la pruebe.

## 1. Objetivo

Una sección «AoE2» en el tablero con tu puntuación, tus civilizaciones y mapas más jugados, tus últimas partidas y la evolución de tu puntuación, con los logos y nombres reales del juego. Rina también responde por voz con datos calculados por el código, sin pasar por Gemma ni por Claude.

## 2. Fuentes de datos

| Dato | Fuente | Notas |
|---|---|---|
| Partidas y clasificación | `aoe-api.worldsedgelink.com/community/leaderboard/` | API del juego. Pública, sin clave y sin documentación oficial |
| Número de cada civilización | Campo `races` de `getAvailableLeaderboards` | Tabla oficial de la misma API |
| Nombres en español | `resources/mx/strings/key-value/key-value-strings-utf8.txt` | Español latino del juego |
| Lista de civilizaciones y mapas | `resources/_common/dat/civilizations.json` y `maps.json` | Unen el nombre con su logo y su icono |
| Logos | `resources/_common/wpfg/resources/civ_techtree/menu_techtree_*.png` | Escudos a color de 104 × 104 px |
| Iconos de mapas | `resources/_common/wpfg/resources/mapicons/` | 8 mapas de `maps.json` no tienen icono |

### Peticiones

| Petición | Uso |
|---|---|
| `getPersonalStat` con `profile_ids` | Puntuación, máxima, victorias, derrotas, racha y puesto por clasificación |
| `getRecentMatchHistory` con `profile_ids` | Partidas: mapa (en `options`), modo, civilización y equipo de cada jugador, resultado y puntuación antes y después |
| `getAvailableLeaderboards` | Tabla de civilizaciones |

### Lo que se comprobó con datos reales

- **El número de civilización no es su posición en `civilizations.json`.** Con esa lista, 29 de 30 civilizaciones salían mal. Con `races`, las 30 coinciden con aoe2companion; una se llama distinto en cada fuente, Indians y Hindustanis, y es la misma.
- **`mapname` no es el mapa que se jugó.** En 26 de tus 42 partidas nombra otro. El real va dentro de `options`, en la clave 10, como el número del nombre del mapa en `maps.json` (`name_string_id`). Las partidas guardadas antes de esta corrección solo se reparan mientras la API las siga entregando; las demás aparecen como «Mapa desconocido».
- **`races` no es continua:** van del 0 al 63 sin el 53 ni el 54, así que no se puede deducir por orden.
- **El historial devuelve como máximo 10 partidas recientes por modo.** Tu perfil dio 42 partidas: 10 de cada modo clasificatorio y 2 personalizadas.
- **Resultado:** `resulttype` 1 es victoria y 0 es derrota. Coincide con la subida o bajada de puntuación en tus 42 partidas.
- **Personalizadas:** también traen puntuación, pero no corresponde a una clasificación. No se usa en la evolución.

## 3. Arquitectura

```text
API del juego ─► tools/aoe2.py ─► core/aoe2.py ─► WebSocket ─► boardUi.ts
                                     │    ▲
Archivos del juego ─► tools/aoe2.py ─┘    │
                                     SQLite (aoe2_matches)
```

| Pieza | Responsabilidad |
|---|---|
| `config/aoe2.json` | Perfil, frecuencia de consulta, modos y clasificaciones |
| `backend/tools/aoe2.py` | Cliente de la API, lectura de archivos del juego y conversión de cada partida |
| `backend/core/aoe2.py` | Sincronización, cálculos, vista del tablero y órdenes de voz |
| `backend/memory/store.py` | Tabla `aoe2_matches` |
| `backend/tools/media.py` | Sirve imágenes locales registradas por el backend |
| `persona/avisos_aoe2.json` | Frases de Rina |
| `app/src/boardUi.ts` y `board.css` | Sección «AoE2» |

## 4. Decisiones

- **Las partidas se guardan en SQLite.** Con un máximo de 10 por modo, el historial útil solo crece si Rina lo acumula.
- **Consulta cada 30 minutos.** Para perder una partida habría que jugar más de 10 de un mismo modo entre dos consultas. También consulta al abrir la sección si pasaron más de 2 minutos. Cada consulta son tres peticiones.
- **Se guarda el nombre de la civilización, no su número.** Si una actualización renumerara `races`, el historial seguiría siendo correcto. La tabla se pide en cada consulta y las civilizaciones se resuelven al guardar.
- **Totales y estadísticas calculadas se muestran por separado.** Victorias y derrotas de la clasificación vienen de la API y cubren toda tu carrera. Civilizaciones y mapas solo cubren lo guardado, y el widget indica cuántas partidas son y desde cuándo.
- **Logos de `civ_techtree`, no de `civ_emblems`.** Los emblemas son dibujos en blanco y negro de 450 × 280 px que se pierden a tamaño pequeño; los escudos conservan color y forma.
- **Los archivos se leen del juego instalado, sin copiarlos al repositorio.** Son material del juego. La carpeta se busca en todas las bibliotecas de Steam.
- **Sin el juego instalado la sección sigue funcionando:** nombres en inglés de la API e icono genérico.
- **La vista responde sin esperar a la API.** Muestra lo guardado y se actualiza sola al terminar la consulta.
- **El perfil va en la configuración.** Rina es de una sola persona: no hace falta leer ni enviar datos de la cuenta de Steam en cada arranque.
- **La voz no nombra civilizaciones.** VOICEVOX lee mal los nombres latinos. La voz da una frase corta en japonés y el subtítulo da el dato, como en deportes.
- **Si la API falla,** se muestra lo guardado con un aviso discreto.

## 5. Etapas

### Etapa 1 — Datos

- [x] `config/aoe2.json` con el perfil y los modos.
- [x] Cliente de la API con errores controlados.
- [x] Lectura de nombres, logos y mapas desde el juego.
- [x] Tabla `aoe2_matches`, sin duplicados.
- [x] Sincronización periódica y al abrir.

### Etapa 2 — Sección del tablero

- [x] Entrada «AoE2» en el menú.
- [x] **Resumen:** tarjetas por clasificación, evolución, racha reciente y civilizaciones favoritas.
- [x] **Civilizaciones:** partidas, victorias, derrotas y porcentaje, con logo.
- [x] **Mapas:** lo mismo, con icono.
- [x] **Partidas:** las últimas, con los jugadores y civilizaciones de cada una.
- [x] Filtro: clasificatorias, 1v1, equipos o todas.

### Etapa 3 — Voz

- [x] «¿Cómo voy en Age?», «mi elo».
- [x] «¿Con qué civilización juego más?», «mis civilizaciones».
- [x] «¿Cómo me va con los francos?».
- [x] «Mis mapas de Age», «mis últimas partidas de Age», «¿cómo me fue en mi última partida?».

### Etapa 4 — Comprobación

- [x] Pruebas con la API simulada.
- [x] Prueba con la API real y tu perfil.
- [x] Prueba de la interfaz con datos reales, en navegador.
- [ ] Que Sebas la pruebe en la app, tras reiniciar Rina.

## 6. Limitaciones

- **La API no es oficial.** Puede cambiar sin aviso; solo se probó con su forma actual.
- **El historial empieza con lo que la API entrega hoy:** unas 40 partidas, y crece desde ahí. Civilizaciones y mapas no reflejan tus partidas antiguas, aunque tus totales por clasificación sí.
- **Solo lo que da la API:** sin build orders, tiempos de avance de edad ni economía. Eso requiere analizar repeticiones.
- **Una civilización nueva** aparece en inglés si el juego instalado aún no tiene su nombre.
- **Los alias de otros jugadores** se guardan con cada partida y pasan a las copias de `rina.db`. Son datos públicos del juego.

## 7. Posibles siguientes pasos

No forman parte de esta fase.

- Analizar repeticiones con [mgz](https://github.com/happyleavesaoc/aoc-mgz): build orders y tiempos de avance. Falta comprobar que lea la versión actual.
- Comentario de Rina al terminar una partida, con el resultado y la civilización.
- Importar partidas antiguas de otra fuente.
