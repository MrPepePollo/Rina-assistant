# Proyecto RINA — Asistente Personal de IA Local

**Versión:** 2.0 — Plan revisado tras interrogatorio, investigación y benchmark
**Fecha:** 2026-10-31; última revisión: 2026-11-01
**Estado:** las 9 etapas y las fases A a C5 construidas, y en marcha la D (movimiento), la D2 (Discord) y la D3 (WhatsApp, construida y apagada); faltan pruebas de Sebas (clics que atraviesan, Lutris, enrutador de órdenes); hoja de ruta en la sección 11
**Plataforma:** CachyOS Linux / GNOME / Wayland
**Enfoque:** Conversación local con personaje; trabajo pesado delegado a Claude Code por suscripción

**Documentos de apoyo**

- [Investigación de modelos, memoria y voz](../reports/Modelo%20memoria%20y%20voz%20Rina.md)
- [Hoja del tablero, generada desde el PMX](../docs/tablero-rina.html)
- [Respuestas de la primera prueba de modelos](../benchmarks/llm/results/rocm/samples.md)
- [Respuestas de la prueba de personaje](../benchmarks/llm/results/persona_v2/samples.md)
- [Enrutador de órdenes: reglas contra herramientas](../reports/Enrutador%20de%20%C3%B3rdenes.md)

---

## 1. Descripción

Rina es una compañera de escritorio inspirada en **Rina Tennoji**, de *Love Live! Nijigasaki*, con avatar 3D, voz sintetizada y memoria. Conversa con Sebas, avisa cuando terminan sus comandos largos, abre sus juegos y su música, y comenta lo que sucede. Es un proyecto personal en un repositorio privado.

**Principio de diseño: quitarle trabajo al modelo pequeño.** El LLM local solo hace lo que exige inmediatez y personaje. Los datos exactos los maneja el código, y lo que requiere más capacidad lo hace Claude Code.

### Experiencia acordada

- Rina habla **100 % en japonés**.
- La pantalla muestra un subtítulo principal en español, escrito con su estilo, y el japonés más pequeño debajo.
- El español es neutro y **conserva anglicismos** de programación y juegos: build, lag, ranked, boss, shader.
- Sebas le habla en español. Existirá un modo para practicar japonés.
- Es una amiga y lo llama **Sebas**. No hay contenido romántico ni NSFW.

## 2. Recursos

| Componente | Especificación |
|---|---|
| Procesador | AMD Ryzen 9 9900X |
| Tarjeta gráfica | AMD Radeon RX 9070 XT, 16 GB (unos 4,2 GB ocupados por el escritorio) |
| Memoria RAM | 32 GB DDR5 |
| Entorno gráfico | GNOME 51 / Wayland |
| Suscripción | Claude Max (sin API key) |
| Aplicaciones | Steam, Lutris, Pear Desktop 3.12.0 |

### Avatar

Modelo PMX de SIFAS All Stars. Según su readme: modelo y texturas de KLab, edición para MMD de schavel y extracción de RayFirefist. **Prohíbe redistribuir y el contenido NSFW**, y no menciona las modificaciones. Por eso se usa solo en privado, con los recursos fuera de cualquier repositorio público. Traje por defecto: TOKIMEKI Runners; el uniforme queda como cambio posterior.

Datos medidos en los dos PMX:

- De 12 000 a 14 000 triángulos, con pesos simples: el render no será un cuello de botella.
- 32 morphs, **todos de material**: cada expresión es geometría que se muestra u oculta.
- El tablero ya está incluido: 17 ojos y 17 bocas, entre ellas `あ い う え お ん`.
- La cabeza no tiene rostro debajo del tablero: toda la expresión facial ocurre en él.
- 25 y 34 cuerpos rígidos para cabello y ropa.

## 3. Arquitectura

| Componente | Decisión | Motivo |
|---|---|---|
| Avatar | `babylon-mmd` | Según su documentación, carga PMX con morphs, física e IK, sin conversión. GLB no conserva morphs de material ni físicas |
| Aplicación | Electron | Tauri usa WebKitGTK en Linux, donde su documentación advierte de WebGL lento sin error visible |
| Audio y labios | WebAudio y tiempos de sílaba de VOICEVOX | Voz y boca comparten el mismo reloj |
| Backend | Python 3.12 o 3.13 con `uv`, y FastAPI | El sistema trae 3.14; algunas librerías nativas pueden tardar en ser compatibles |
| LLM | Ollama con **Gemma 4 12B QAT** | Mejor personaje y subtítulos en la prueba |
| Voz | VOICEVOX en CPU, con filtro propio de entonación | Da tiempos por sílaba; AivisSpeech devuelve 0.0 ficticio |
| Reconocimiento de voz | Whisper large-v3-turbo con faster-whisper en CPU | Medido en la Etapa 8; whisper.cpp con Vulkan no se pudo comparar |
| Memoria | SQLite estructurado con FTS5, sin grafo | Con 8B, el grafo empató en un estudio y costó mucho más |
| Delegación | `claude -p` con la sesión Max | Sin API key; `ANTHROPIC_API_KEY` se elimina del entorno del proceso |
| Herramientas | Funciones Python en lista cerrada | Sin framework de agentes |
| Música en Discord | `discord.py` 2.7 o superior y `pw-record` | Discord exige cifrado de voz desde marzo de 2026, y esta versión lo soporta. Corre en el mismo bucle del backend para compartir `PearClient`, pero no ve el resto de Rina |

### Reparto de responsabilidades

| Código, sin LLM | LLM local | Claude Code |
|---|---|---|
| Tiempo de juego, duración y salida de comandos | Diálogo inmediato | Búsqueda web |
| Fechas («ayer», «昨日») | Subtítulo en español | Diagnóstico de fallos y revisión de repositorios |
| Anuncio del tablero | Elección de expresión | Resúmenes diarios de memoria |
| Rotación de comentarios | Elección de herramienta | Banco de comentarios y guía de estilo |

### Flujo de una respuesta

```text
Sebas (texto o micrófono)
   │
   ▼
Backend ── memoria SQL ──► contexto
   │
   ├─ regla reconocida ──► función, sin modelo
   ├─ ninguna regla ──► Gemma elige de la lista cerrada ──► el código valida y aplica los permisos
   ├─ acción inmediata ──► herramienta local ──► nota de resultado
   ├─ tarea pesada ──► Rina avisa ──► claude -p en segundo plano ──► nota de resultado
   ▼
Gemma ──► { expression, ja, es } en streaming
   │
   ├─ Código: decide si anuncia el tablero
   ├─ Electron: cambia la cara del tablero y muestra el subtítulo
   └─ VOICEVOX: audio_query ──► filtro ──► audio y tiempos de sílaba ──► boca
```

## 4. Personaje

### Forma de hablar

Lo que más importa de la voz es **la manera de hablar de Rina**, no su timbre. Rasgos confirmados por Sebas: voz contenida y algo plana, frases cortas, pausas, comentarios secos y anuncio del tablero.

1. **Texto.** Prompt, ejemplos y guía de estilo. La prueba con ejemplos eliminó las formas corteses y el «no soy buena jugando».
2. **Entonación.** Se usa la entonación propia de la voz, con un leve aumento de tono. El filtro probado (rango reducido, pausas y final plano) queda desactivado porque Sebas prefirió la voz sin él.

**Corpus:** las 40 frases están en `persona/frases.txt`, con sus fuentes al lado. Claude Code las convierte en la guía y los ejemplos. Se quedan en el repositorio privado. Se usan las 40, porque el subconjunto oficial no incluye comentarios secos. Las etiquetas de tono son inferidas del texto, así que la entonación se ajusta por oído.

Lo que el corpus corrige del prompt:

- **Más breve:** mediana de 11,5 caracteres sin contar el tablero, frente a 32 de Gemma 12B en la primera prueba.
- **Pausas escritas:** 9 de 32 frases usan `……` y 16 de 32 usan comas.
- **Sin formas corteses, salvo excepciones juguetonas:** `あなた、にぶにぶです` muestra que no es una prohibición absoluta.
- **Sin copiar frases dependientes de su escena:** L18 y L20 no sirven como ejemplos directos; L08 se dirige a un gato.

### Límites

- **No se clona la voz de Chiemi Tanaka** ni la de otra persona real sin su consentimiento.
- No se usan grabaciones de la actriz para entrenar, convertir ni medir la entonación.
- El resultado será parecido en estilo, no idéntico.
- La voz elegida a ciegas es Nurse Robo Type T (crédito `VOICEVOX:ナースロボ＿タイプＴ`).
- El crédito de VOICEVOX aparece en la pantalla «acerca de».
- Las variantes 楽々 y 内緒話 no se usan según la emoción: la voz se mantiene contenida y el tablero expresa. El susurro queda para momentos puntuales.

### Rina-chan Board

La cara cambia en **cada** respuesta según `expression`. El anuncio hablado lo decide el **código**, con un intervalo mínimo y azar, porque los modelos casi no lo usaron de forma espontánea (12B lo mencionó en 1 de 75 respuestas). El subtítulo conserva el nombre: `Rina-chan Board: ¡nikkorin!`.

El anuncio suele ir **después** de la frase, y a veces antes, según el corpus: el código debe alternar, con preferencia por el final. Su vocabulario sale de la [lista oficial de 143 anuncios del manual de Bandai](https://toy.bandai.co.jp/manuals/files/2675827.pdf), página 9, con la forma `璃奈ちゃんボード、●●`. El modelo solo tiene 16 ojos y 16 bocas además de los neutrales, así que varios anuncios comparten cara: cada emoción tiene su propia lista de anuncios y una cara. Se conserva una selección en la configuración, no el manual.

Punto de partida, por validar sobre el modelo:

| Expresión | Ojos | Boca | Uso |
|---|---|---|---|
| にっこりん | Laugh | Laugh | Algo salió bien |
| テレテレ | Emberessed | Emberessed | Cumplidos |
| むんっ | Angry | Angry | Un reto |
| しゅん | Sad | Sad | Algo salió mal |
| ワクワク | Openwide | Laugh | Curiosidad o juego |
| びっくり | Special Surprised | Surprised | Sorpresa |
| ガーン | Special Shock | Shock | Error grave |
| Pensando | Special Troubled | Troubled | Buscando o trabajando |
| Guiño | Special WinkL | Tehepero | Bromas |
| Parpadeo | Closed | La actual | Reposo |

Mientras habla, la boca del tablero alterna `あ い う え お ん` según las sílabas. Las caras son piezas discretas, sin mezcla gradual. Más adelante se podrán dibujar caras nuevas.

## 5. Capacidades

### Comandos largos

- Hook de zsh: avisa de cualquier comando de más de un minuto, con duración y código de salida.
- `rina run -- comando`: además captura el final de la salida.
- Sebas también puede pegar un log o pasar un archivo.
- Si falla, Rina ofrece revisarlo. Con su visto bueno, Claude Code analiza en solo lectura.

### Juegos

- Alias en configuración: «age» = Age of Empires II: DE (Steam 813780).
- Rina abre el juego, detecta el inicio y el fin de su proceso y guarda la sesión en SQLite. También cuenta las partidas abiertas desde Steam o Lutris.
- Al abrir usa un **banco de comentarios** por juego, generado una vez con Claude Code: cada comentario trae expresión, japonés y español, y rota sin repetir. La prueba con Baldur's Gate 3 produjo 6 comentarios concretos en 23 s.
- Al volver, responde con el dato real: «jugaste 2 h 13 min».
- Durante la partida, el LLM se descarga y Rina se oculta. No hay comentarios en vivo ni visión de pantalla; quedan para el futuro.

### Búsqueda web

- Se activa con «busca…», «qué noticias hay de…» o «¿es verdad que…?».
- Haiku para dudas y noticias; Sonnet para verificar o si Sebas lo pide.
- Corre con `claude -p` desde una carpeta vacía, y solo envía la pregunta.
- Tardó entre 14 y 17 s en una prueba, así que Rina avisa y responde al terminar. Las fuentes van al panel.

### Música con Pear

- Plugin API Server: buscar, poner en cola, reproducir, pausar, siguiente, volumen y canción actual.
- **Debe limitarse a `127.0.0.1`**: por defecto escucha en todas las interfaces, en el puerto 26538.
- Pear pide autorizar a Rina la primera vez. Rina nunca toca las credenciales de la cuenta.
- Memoria: lo que suena en Pear y lo que Sebas le diga, con opción de pausar el registro. Sin LLM.
- Rutas, cuerpos y autorización leídos del paquete instalado (3.12.0) y probados con la aplicación en marcha.

### Memoria

- Tablas: `messages`, `preferences`, `facts` con validez temporal, `events`, `summaries`, `summary_sources` y `memory_fts`. El esquema está en las notas de investigación.
- Eventos de juegos, música y comandos: telemetría local, sin LLM.
- Preferencias y resúmenes visibles y borrables.
- Resumen diario con Claude Code; las sesiones privadas se excluyen y los secretos se filtran. Esos resúmenes salen del PC por decisión de Sebas.
- FTS5 tiene un punto débil: `trigram` no encuentra términos japoneses de menos de tres caracteres; esas búsquedas usan `LIKE`.
- **Condición para un grafo:** dos evaluaciones separadas por un mes como mínimo. Al menos 20 % de los fallos deben ser relacionales de varios saltos, o haber más de unas 5000 entidades enlazadas, y el extractor debe alcanzar 0,8 de F1 en español y japonés. Los umbrales son de criterio.

### Permisos, con el límite en el código

| Nivel | Acciones |
|---|---|
| **Sin confirmación** | Leer información permitida, abrir juegos, controlar Pear, buscar en la web si Sebas lo pide, análisis de Claude Code en solo lectura si Sebas lo pide |
| **Con confirmación** | Otras aplicaciones de la lista; cualquier escritura o ejecución de Claude Code |
| **Nunca** | Que el modelo local ejecute comandos libres o modifique archivos |

Toda acción queda registrada.

Cuando quien elige es el modelo (enrutador, Fase C5), que crea que Sebas pidió algo no equivale a que lo pidiera. Por eso buscar con Claude, las noticias y cambiar los pendientes pasan a **con confirmación**. Comandos, archivos, Discord y capturas no están entre sus herramientas.

## 6. Recursos del sistema

- Máximo unos 10 GB de VRAM para el LLM. En la prueba, 12B añadió 8,17 GB y E4B 4,55 GB.
- Modelo descargado tras 10 a 15 minutos sin uso. La recarga en frío tardó unos 3 s.
- VOICEVOX y Whisper en CPU, salvo que la medición aconseje otra cosa.
- Modo juego: descarga el LLM y oculta a Rina.
- Ollama: 0.40.13 con ROCm en Docker para las pruebas. El modo de instalación definitivo se decide en la Etapa 3. Solo se conserva Gemma 12B; E4B se borró a pedido de Sebas y puede volver a descargarse (`gemma4:e4b-it-qat`).

## 7. Resultados del benchmark

Ollama 0.40.13, ROCm, `num_ctx` 8192 y `think: false`.

| Modelo | VRAM añadida | Primera frase | Formas corteses | Letras latinas | Anglicismos | Herramientas |
|---|---|---|---|---|---|---|
| **Gemma 4 12B QAT** | 8,17 GB | 0,47 s | 0 % | 7 % | 90 % | 94 % |
| Gemma 4 E4B | 4,55 GB | 0,34 s | 0 % | 11 % | 83 % | 94 % |
| Qwen3-8B | 6,28 GB | 0,29 s | 16 % | 21 % | 80 % | 94 % |
| Qwen3.5-9B | 6,83 GB | 0,44 s | 25 % | 25 % | 70 % | 94 % |
| Nemotron JP | 6,61 GB | 0,91 s | 25 % | 39 % | 97 % | 67 % |
| Qwen3 Swallow | 5,99 GB | 0,34 s | 15 % | 36 % | 80 % | 50 % |

Prueba de personaje con ejemplos: sin formas corteses y sin decir que es mala jugando. Al abrir juegos, el LLM siguió repitiendo «起動したよ» y usando `neutral`; de ahí el banco de comentarios.

**Límites:** la evaluación de calidad no fue a ciegas ni de un hablante nativo. Falta medir el tiempo hasta el primer audio y la comparación con Vulkan. La métrica de datos en el subtítulo no contemplaba cifras escritas con palabras.

## 8. Etapas

El orden importa más que las fechas: cada etapa deja algo usable.

### Etapa 1 — Prueba del avatar

**Estado:** superada el 2026-10-31, con la transparencia confirmada por Sebas sobre su escritorio. Código en `app/`, y se ejecuta con `pnpm start`.

- [x] Crear el proyecto Electron con `babylon-mmd`.
- [x] Cargar el PMX de TOKIMEKI con texturas.
- [x] Probar el fondo transparente en la imagen capturada (alfa 0 en la esquina y 255 en el torso).
- [x] Confirmar a ojo la transparencia sobre el escritorio.
- [x] Activar los morphs del tablero: 10 caras verificadas.
- [x] Comprobar que la física mueve cabello, falda y corbata.
- [x] Medir memoria y FPS.
- [x] Sustituir la pose de brazos abiertos por poses con transición suave.

**Medido:** carga en menos de 100 ms una vez iniciada la app, 56 FPS con límite de 60, 8 % de GPU, unos 160 MB de VRAM y unos 750 MB de memoria sumando procesos (cuenta dos veces la memoria compartida).

**Hallazgos**

- **Wayland nativo:** funciona sin ajustes. Al quedar tapada, la ventana deja de dibujarse (bajó a 1-4 FPS) y `setAlwaysOnTop` no la mantuvo visible.
- **XWayland:** funciona con `--ozone-platform=x11` en la línea de comandos, sin forzar Vulkan. Corregido en la Etapa 4: antes se aplicaba con `appendSwitch`, que solo llega a los procesos hijos. La GPU quedaba en X11 y la ventana en Wayland, así que se oía a Rina pero la ventana no aparecía. Las mediciones de 56 FPS en XWayland de esta etapa se tomaron con ese fallo y no son válidas.
- **Verificación:** `capturePage` lee lo que dibuja la app, no lo que llega a la pantalla. Para comprobar que la ventana se ve hay que leer sus píxeles en el servidor X (`import -window`) o mirarla.
- **Física:** en reposo, las piezas se mueven entre 0,2° y 3°. Con el cuerpo oscilando con fuerza, el cabello llegó a 155° pese al límite de unos 10° de sus joints, así que los gestos rápidos deben probarse por posible atravesamiento.
- **Sin probar:** animaciones VMD y el uniforme, que no tiene huesos de dedos.

### Animación

Capas, de abajo arriba:

1. **Pose base** en `app/src/poses.ts`, con transición suave. Ya existen `reposo` y `animada`, inspirada en la portada. El modelo no incluye archivos de pose.
2. **Reposo** (`app/src/motion.ts`): respiración, mirada que salta a puntos al azar, cambio de peso con los pies fijos por IK, vaivén de brazos, manos relajadas y parpadeo. Cada 7 a 18 s, un gesto suelto: mirar a un lado, ladear la cabeza, tocarse el audífono, estirarse o balancearse. Hecho.
3. **Física** de cabello, falda, corbata y cola. Hecho.
4. **Gestos por estado:** al hablar, asiente y mueve los antebrazos; al pensar, mira hacia arriba, despacio y con la mano en el mentón; al escuchar, se inclina y asiente. Al abrir saluda, y algunas expresiones llevan su reacción: `wakuwaku` celebra, `bikkuri` y `gaan` dan un respingo, `teretere` aparta la mirada. Lo elige el código, nunca el LLM. Hecho.
5. **Animaciones VMD** para gestos más complejos y momentos especiales. Se desarrollan así:
   - **Prueba técnica (Etapa 3):** cargar un VMD con `createRuntimeAnimation`, comprobar los huesos y morphs compatibles, y que la física no atraviese el modelo.
   - **Mezcla con las demás capas:** mientras suena un VMD, lo procedural se apaga en un tercio de segundo y vuelve al terminar. El tablero sigue bajo el control de Rina salvo que la animación lo necesite. Falta la transición suave de los huesos que el VMD mueve, al entrar y al salir.
   - **Catálogo en `assets/motions/`, fuera de git:** cada archivo guarda autor, fuente, licencia y su asociación con eventos, como saludar, celebrar o bailar al sonar música.
   - **Licencias:** solo animaciones que permitan este uso, respetando crédito y restricciones; no se redistribuyen. Las que Sebas aporte también se revisan.
   - **Disparadores:** los elige el código según eventos o la expresión, no el LLM.

### Etapa 2 — Voz y estilo

**Estado:** terminada. Voz elegida a ciegas: **Nurse Robo Type T, estilo normal (ID 47), sin filtro de entonación y con tono +0,02**.

- [x] Levantar VOICEVOX en Docker (CPU). Imagen de 4,37 GB; unos 375 MB de memoria.
- [x] Medir el tiempo de síntesis: unas 10 veces más rápido que el tiempo real con Nurse Robo Type T.
- [x] Confirmar los tiempos reales de `audio_query`: la boca coincide con el audio a menos de 60 ms.
- [x] Comparar a ciegas las voces candidatas.
- [x] Elegir el aumento de tono: +0,02.
- [x] Crear la ficha híbrida de gustos (`persona/gustos.json`), con el origen de cada dato.
- [x] Reunir las frases de Sebas y crear la guía de estilo (`persona/`).
- [x] Escribir el filtro de entonación (`backend/tts/voicevox.py`). Sebas prefirió la voz sin él; queda desactivado.
- [x] Crear el diccionario de términos (`config/voice_terms.json`).

**Hallazgos**

- El motor omitía «璃奈» y leía mal «pnpm» y «ranked»: el diccionario lo corrige. El resto de los términos técnicos revisados se leen bien.
- Una pregunta añade una sílaba final que no aparece en la consulta; la línea de tiempo la contempla.
- Con la guía, Gemma 12B pasó de una mediana de 32 caracteres a unos 12, cerca de los 11,5 del corpus, y sin formas corteses. Su uso de `……` sigue por encima del corpus; en la Etapa 3 el código limitará su frecuencia.
- Con frases largas pierde detalle útil: las explicaciones técnicas irán al panel, no a la voz.
- `speedScale` queda en 1: la línea de tiempo de la boca sale de la misma consulta que usa el audio.
- La ficha dio opiniones claras sobre juego favorito, Linux y postre, y usó las 1937 horas reales de AoE2. Aún duda al comparar dos juegos y responde mal a «qué anime me recomiendas».
- Los gustos de Rina son un híbrido: canon más preferencias inventadas según los hábitos de Sebas. No deben presentarse como canon.

### Etapa 3 — MVP

**Estado:** terminada el 2026-10-31, a falta de que Sebas la pruebe. Se ejecuta con `scripts/rina.sh`.

- [x] Backend con FastAPI y WebSocket; solo acepta el origen `rina://app`.
- [x] Gemma con `{ expression, ja, es }`.
- [x] Voz Nurse Robo Type T con tono +0,02.
- [x] Subtítulos en español con el japonés debajo; trato masculino para Sebas.
- [x] Boca sincronizada con el reloj del audio y parpadeo.
- [x] Tablero con 10 caras, anuncio por código y posición variable.
- [x] Estados de reposo, pensamiento y respuesta, con poses por expresión.
- [x] Memoria en SQLite: historial y «recuerda que…».
- [x] Cancelación con `Esc` y recuperación de errores.
- [x] Prueba técnica de VMD con un saludo propio (`scripts/make_test_vmd.py`).
- [x] Ventana compacta: busto de 300×400 en la esquina inferior derecha o cuerpo entero de 320×640, con tamaño ajustable, siempre visible por defecto y arrastrable. Recuerda vista, tamaño y posición en `data/window.json`.

**Criterios de aceptación**

1. ✅ Rina se inicia localmente con texturas y esqueleto correctos.
2. ✅ Una pregunta en español recibe respuesta coherente en japonés, con subtítulo.
3. ✅ Primer audio en 1,0 a 1,3 s con el modelo cargado. En frío, unos 4,2 s.
4. ✅ La boca se mueve con las sílabas y el tablero cambia según la respuesta.
5. ✅ Recordó una preferencia tras reiniciar, con el modelo real.
6. ✅ Todas las conexiones son locales. No se probó desconectando la red.
7. ✅ Sin Ollama ni VOICEVOX responde con un mensaje de error y no se cierra. Las rutas de voz caída y cancelación se cubrieron con pruebas simuladas.

**Decisiones de implementación**

- **XWayland por defecto:** con Wayland nativo, GNOME no deja colocar la ventana ni mantenerla visible. `scripts/rina.sh` usa `--ozone-platform=x11`. Sebas confirmó a ojo la nitidez y el fondo transparente.
- **Sin streaming por frase:** las respuestas son tan breves que la respuesta completa basta para cumplir el objetivo de latencia. Se reconsiderará si crecen.
- **VMD:** se carga y anima bien sobre la pose base, y el tablero se conserva. Falta una transición suave al entrar o salir de una animación que no empiece y termine en la pose base, y probar animaciones de terceros.

**Pendiente del personaje**

- Aún duda al comparar dos juegos, y a veces se contenta con respuestas genéricas.
- Pasan algunos errores de traducción y de concordancia en los subtítulos.
- Falta evaluar conversaciones largas.

### Etapa 4 — Comandos largos

**Estado:** terminada el 2026-10-31. Hook y `rina` instalados por Sebas y probados con su `.zshrc` real.

- [x] Hook de zsh (`scripts/rina.zsh`) y `rina run` (`scripts/rina_cli.py`, sin dependencias).
- [x] `rina log archivo`, `comando | rina log` y logs pegados en el chat, con recorte a 4000 caracteres.
- [x] Filtro de secretos en comandos, salida capturada y mensajes del chat (`backend/core/redact.py`).
- [x] Aviso con voz y cara según el resultado (`persona/avisos_comandos.json`).
- [x] Cola de avisos: esperan a que Rina termine de hablar y no se mezclan con una respuesta en curso.
- [x] Nota con los últimos comandos para que el modelo pueda responder «¿qué falló?».

**Decisiones de implementación**

- **Avisos sin LLM:** salen de un banco de frases con rotación. La duración y el código son exactos, y no se carga el modelo mientras Sebas juega. El comando aparece en el subtítulo, no en la voz.
- **Endpoint local con token:** `POST /events/*` exige `data/event.token`, con permisos 600. Una página web no puede leerlo, así que no puede hacer hablar a Rina.
- **Sin aviso:** Ctrl+C, Ctrl+Z y programas interactivos (`config/commands.json`). `python` solo se ignora si va sin argumentos; `python entrena.py` sí avisa. `rina run` avisa siempre, salvo que se cancele.
- **`rina run` usa una terminal propia:** el comando conserva colores, barras de progreso y entrada interactiva. Ctrl+Z queda desactivado dentro de él.
- **Sin Rina abierta:** el hook descarta el aviso sin decir nada; `rina run` lo indica y conserva el código de salida.

**Pendiente**

- Rina aún no ofrece revisar un fallo: llega con Claude Code en la Etapa 6.
- El filtro funciona con patrones conocidos y no garantiza encontrar todo secreto. La salida se guarda sin caducidad en `data/rina.db`; hay que repasarlo antes de enviarla a Claude en la Etapa 6.
- Probado con un umbral de 2 s; falta usarlo a diario con comandos de verdad y con el umbral de 60 s.

### Etapa 5 — Juegos

**Estado:** terminada el 2026-10-31. Sebas la probó con AoE2 real: abrió, se ocultó, volvió y dio el tiempo con un comentario del banco. **Falta probar un juego de Lutris.**

- [x] Catálogo desde Steam y Lutris, con alias (`backend/tools/games.py`, `config/games.json`).
- [x] Lanzamiento sin shell y detección del proceso, incluidas las partidas abiertas fuera de Rina.
- [x] Banco de comentarios con Claude, generado por juego la primera vez que se abre (`backend/core/game_comments.py`). El de AoE2 ya está en `data/comentarios/`.
- [x] Modo juego: descarga el LLM, oculta a Rina y deja de dibujar. Vuelve sola al cerrar el juego, o con `rina show`.
- [x] Respuesta con el tiempo real al volver y a «¿cuánto jugué ayer?».

**Decisiones de implementación**

- **Sin LLM:** abrir un juego y responder por el tiempo jugado lo resuelve el código, así que no carga el modelo. Si se pide abrir algo fuera de la lista, Rina lo dice en lugar de fingir.
- **Detección:** Steam, por `reaper SteamLaunch AppId=N`, formato confirmado en `gameprocess_log.txt`. Lutris, por `lutris-wrapper: nombre`, leído de su código. Revisión cada 5 s; dos revisiones sin proceso cierran la sesión.
- **Durante la partida:** los comandos largos se registran sin voz. Conviene decidir tras usarlo si al volver debe resumirlos.
- **Claude:** para el banco solo salen el nombre del juego y el carácter de Rina (`persona/prompt.txt`). Sin herramientas, en carpeta vacía y sin API key. Si falla, usa frases genéricas y lo reintenta en el siguiente arranque.
- **Primera apertura de cada juego:** usa frases genéricas, porque el banco tarda unos 20 s y queda para la siguiente.
- **Tiempo jugado:** solo incluye lo que Rina registró, no el historial de Steam. Mide el proceso abierto, con menús y cargas: una partida de 25 min quedó como 35 min 8 s.

**Pendiente**

- **Parpadeo sin reproducir:** Sebas vio uno al escribirle tras volver de AoE2. En una repetición con un proceso simulado, leyendo la ventana en X y con el modelo descargado, no hubo fotogramas vacíos, pérdida de WebGL ni pausas de dibujo; los únicos cambios bruscos fueron el subtítulo al aparecer o desaparecer. Esa lectura no ve lo que hace el compositor de GNOME. Sebas lo describió como un parpadeo muy breve de toda la ventana, sin impacto. Apunta a la presentación o al compositor; solo se investiga si se repite.

### Etapa 6 — Claude

**Estado:** terminada el 2026-10-31 y probada con Claude real, la app y datos temporales. Falta usarla a diario: el primer resumen real saldrá cuando un día terminado tenga al menos 4 mensajes de Sebas.

- [x] Envoltorio de `claude -p`: cola, tiempo límite, cancelación, entorno limpio y carpeta aislada (`backend/claude/cli.py`).
- [x] Búsqueda web y diagnóstico de comandos: Rina ofrece revisar un fallo y usa la salida ya guardada (`backend/core/delegate.py`).
- [x] Resumen diario de memoria, con revisión y borrado (`backend/core/summaries.py`, `rina memoria`).
- [x] Modo privado por chat, persistente.
- [x] Panel «Ver detalle» con la explicación y las fuentes.

**Qué sale del PC y cuándo**

| Función | Se activa | Sale | Herramientas de Claude |
|---|---|---|---|
| Búsqueda | Sebas la pide | Su pregunta y el carácter de Rina | Solo web, desde carpeta vacía |
| Revisión | Sebas la pide o dice «sí» a la oferta | Comando, código y salida filtrada; Claude puede leer archivos del proyecto | Solo lectura en esa carpeta; sin web ni Bash |
| Resumen | Una vez al día | Mensajes no privados, nombres de comandos y partidas | Ninguna |

**Decisiones de implementación**

- **Modelos:** Haiku para búsquedas; Sonnet con esfuerzo medio para los resúmenes, que Rina escribe en primera persona (pedido de Sebas: Haiku añadía imprecisiones); Sonnet para verificar, revisar fallos o con «a fondo» y «con sonnet».
- **Sin LLM local:** Claude redacta también la frase de Rina, así que no se carga Gemma. Lo que no pasa el filtro cae a una frase genérica y conserva el subtítulo.
- **Revisión:** no lee archivos si el comando se lanzó desde la carpeta personal, la raíz o `/tmp`. Se deniegan `.env`, claves y credenciales por patrón; un secreto escrito en otro archivo del proyecto sí podría leerse.
- **Escritura y ejecución de Claude:** no existen. El nivel «con confirmación» queda sin usar hasta que haga falta.
- **Durante una partida:** el resultado de Claude espera y se dice al volver.
- **Resumen borrado:** no se regenera. Si Claude falla, se reintenta al día siguiente.
- **Fechas:** el código convierte cada resumen a «昨日» u otro día relativo antes de dárselo a Gemma.

**Medido**

- Búsqueda con Haiku: 23 s. Revisión con Sonnet: 23 s, y halló la causa exacta sin leer el `.env` de prueba ni obedecer una instrucción maliciosa en la salida.
- En Electron, dos búsquedas coincidieron en la versión, pero dieron fechas distintas. Para datos importantes conviene «¿es verdad que…?» o mirar las fuentes.

**Pendiente**

- No hay indicador visual del modo privado; se consulta con `rina memoria`.
- `Esc` corta la voz, pero no la consulta en curso: para eso se escribe «cancela la búsqueda».

### Etapa 7 — Música

**Estado:** terminada el 2026-10-31 y probada con Pear real.

- [x] Activar y probar el API Server de Pear en `127.0.0.1`.
- [x] Buscar y reproducir por texto, cola, pausa, siguiente, anterior, volumen y «qué suena» (`backend/tools/music.py`, `backend/core/music.py`).
- [x] Registro de escucha y gustos: suma el tiempo realmente escuchado, sin pausas ni canciones saltadas. Se detiene en modo privado o con «pausa el registro», y se borra con `rina memoria borrar musica`.

**Decisiones de implementación**

- **Sin LLM:** las órdenes y «qué escuché hoy» las resuelve el código. Desde la Fase C5, «pon X» con un título suelto consulta antes al modelo. Rina dice una frase corta y el título va en el subtítulo, porque la voz lee mal los nombres en otros idiomas.
- **Autorización:** el diálogo de Pear solo se abre cuando Sebas pide música; el registro en segundo plano nunca lo abre. El token se guarda con permisos 600.
- **Exposición a la red:** Rina no cambia los ajustes de Pear. Si detecta que escucha fuera de `127.0.0.1`, lo avisa una vez.
- **Fuera del resumen:** el registro de música no se envía a Claude; sus artistas más escuchados solo llegan a Gemma.
- **«Pon» espera a la cola:** Pear inserta sin esperar, y saltar enseguida ponía otra canción. Ahora confirma que la canción quedó siguiente y que suena; si no, dice que quedó en la cola.
- **Volumen:** Pear 3.12.0 no informa el real (la API da 0 y el canal en vivo 100, aunque se haya fijado otro). Rina no lo lee: «sube el volumen» parte del último número que Sebas le dio y, sin él, pide uno. La escala es de 0 a 100. Se entienden también «sube el volumen a 80», «súbelo a 80», «baja la música a 40» y «volumen a ochenta»: antes, esas frases llegaban a Gemma y no cambiaban nada (fallo que vio Sebas).
- **Búsquedas sin coincidencia:** YouTube Music siempre devuelve algo. Rina lo pone, pero aclara que no encontró lo pedido.

**Medido:** autorización en 5,8 s; `pon` entre 1,7 y 2,8 s; órdenes directas en menos de 0,6 s, sin cargar Gemma.

**Pendiente**

- Una prueba de la Etapa 7 dejó el volumen de Pear en un valor distinto al de Sebas, sin poder restaurarlo: él debe ajustarlo.
- Gemma aún escribe a veces nombres en letras latinas pese a la regla de katakana, y la voz puede leerlos mal.
- No se probó con un Pear sin ninguna canción cargada.

### Etapa 7b — Rina-chan Board

**Estado:** segunda versión construida el 2026-10-31 tras la revisión de Sebas, y probada con datos reales de ESPN, Claude y Pear. Falta que él la use y dé su opinión.

Idea de Sebas: al pedir información, Rina dice «abriendo Rina-chan Board», **la ventana se expande, el modelo se oculta y toda la interfaz pasa a ser el tablero**, con buen espacio para trabajar. Al cerrarlo, Rina vuelve exactamente donde estaba. Se descartó dibujar sobre el tablero del modelo 3D, por ser demasiado pequeño.

- [x] Ventana de 860×580 (o lo que permita la pantalla) con marco cian, franja rosa, cuadrícula blanca y **todo en tipografía de puntos** (DotGothic16, licencia OFL, que incluye japonés) y titulares en matriz LED (`app/src/boardUi.ts`, `app/src/dotFont.ts`, `app/src/board.css`).
- [x] Cara LED que va cambiando en reposo y muestra la expresión al responder, con parpadeo y boca al hablar; estrellas de puntos y reloj en el encabezado.
- [x] Icono propio (`scripts/make_icon.py`) y lanzador de GNOME (`scripts/install_desktop.sh`).
- [x] **Partidos:** logos reales de equipos y ligas en puntos, marcador LED, refresco cada 30 s mientras haya partidos sin terminar, alerta «GOL!» al cambiar un marcador y detalle al pulsar (goleadores, rojas y racha).
- [x] **Reproductor:** portada en puntos (al pulsarla, la foto real), progreso con salto al pulsar, anterior, reproducir o pausar, siguiente y canción que sigue, sincronizado con Pear cada 3 s. El ecualizador es decorativo: no mide el audio.
- [x] **Lanzamiento:** cuenta atrás de días, horas, minutos y segundos en vivo, con imagen.
- [x] **Noticias:** noticia destacada con imagen que rota cada 7 s (se detiene con el cursor encima) y lista pulsable.
- [x] **Partida:** imagen de Steam, tiempo y barras de la última semana. **Comando:** resultado, últimas líneas y botón «Revisar con Claude».
- [x] Lista de widgets recientes en un lateral, y sugerencias cuando está vacío.
- [x] Subtítulos y chat como pie del tablero, sin bordes ajenos.

**Decisiones de implementación**

- **Catálogo cerrado:** Claude solo rellena datos y el código dibuja, siempre como texto. Los días restantes los calcula el código a partir de la fecha.
- **Qué abre el tablero:** solo lo pedido. Los avisos de comandos y el resumen de partida quedan en la lista sin abrirlo ni pasar al frente.
- **Foco:** al abrirse pasa al frente; al cambiar a otra ventana deja de estar siempre encima, porque es un espacio de trabajo.
- **Fútbol sin LLM ni Claude:** ESPN responde en menos de 0,4 s, sin clave y con marcadores en vivo. Las horas se convierten a la zona local.
- **Imágenes por el backend (`backend/tools/media.py`):** la página solo pide identificadores registrados y las convierte a puntos. Sin SVG, con límite de tamaño y caché en `data/cache/media/`. Las de noticias y lanzamientos salen de la etiqueta `og:image` de la propia página; esas direcciones vienen de la web y se rechazan si apuntan a la red local, también tras redirecciones.
- **Lanzamientos con Sonnet y noticias con Haiku.** Claude recibe fecha, hora y zona horaria, porque sin ellas «hoy» no significaba nada.
- **Modelo oculto, pero activo a 10 FPS:** en XWayland, sin fotogramas de WebGL la ventana deja de presentar los cambios de la página y la pantalla queda desfasada. Un latido por CSS no bastó.

**Medido en la primera versión:** un widget nuevo se ve en menos de 0,7 s en la ventana real. GPU: 1,1 % con el tablero y 7,3 % con Rina a 60 FPS. Falta repetirlo con los widgets animados.

**Riesgos y pendiente**

- **La API de ESPN no es oficial:** puede cambiar o dejar de responder. Si cae, Rina lo dice y no inventa datos. Alternativa: otra API deportiva con clave.
- **Los datos de lanzamientos y noticias dependen de la búsqueda:** Rina muestra las fuentes para comprobarlos.
- **Probado solo con simulación:** la alerta de gol con un cambio real de marcador, y la espera de resultados durante una partida.
- **Imágenes de noticias:** no todas las páginas declaran una o permiten descargarla. Sin imagen se muestra un icono LED.
- **No hay DESIGN.md ni PRODUCT.md:** el diseño vive en el código de `app/index.html`.

### Etapa 8 — Micrófono y práctica

**Estado:** terminada el 2026-10-31. Sebas la probó con su voz y con su atajo de teclado: funciona. La precisión de la tabla se midió con voces sintéticas.

- [x] Medir faster-whisper en CPU (`benchmarks/stt/bench.py`). **whisper.cpp con Vulkan no se midió:** el sistema de permisos bloqueó clonar y compilar código externo.
- [x] Pulsar para hablar: botón o F8 mantenidos, en español por defecto. `rina escucha` lo activa sin foco y termina tras un silencio.
- [x] Interrupción: al pulsar, Rina se calla y se cancela lo que estaba pensando.
- [x] Filtro de su propia voz: calla antes de abrir el micrófono, cancelación de eco, y los avisos esperan mientras escucha.
- [x] Modo de práctica de japonés: 30 frases en tres niveles (`persona/practica.json`), comparación por sonidos, «más lento» y conversación fácil con Gemma.

- [x] Vista con Rina rediseñada con el lenguaje del tablero (`app/src/avatar.css`): chat, subtítulo y botones con iconos LED, sin saltos al aparecer, y medidor de voz en puntos.

**Medición** (20 frases; español con espeak y japonés con VOICEVOX; 8 hilos, int8):

| Modelo | Acierto ES | Acierto JA | Por frase | Memoria |
|---|---|---|---|---|
| **large-v3-turbo (elegido)** | 96 % | 98 % | 1,2 s | 1,1 GB |
| small | 82 % | 96 % | 0,5 s | sin medir |

Se eligió turbo porque `small` confundía justo lo que Sebas dirá: «Premier», «Aerosmith», «GTA» o «build». Con 12 hilos no mejora. De soltar el botón al primer audio pasan de 1,6 a 2,3 s con el modelo local ya cargado.

**Decisiones de implementación**

- **Privacidad:** el micrófono solo se abre mientras se habla y el audio se queda en memoria; se guarda el texto, como un mensaje escrito. En la práctica también se guarda lo que entendió.
- **Memoria:** Whisper se carga al pulsar (1,1 s) y se descarga tras 10 minutos sin uso o al empezar una partida: de 1145 a 212 MB, gracias a `malloc_trim`.
- **Lo oído sigue el flujo escrito:** abrir juegos, música, tablero y búsquedas funcionan igual por voz, y el filtro de secretos también actúa.
- **Alucinaciones:** filtro de voz (VAD) y lista de frases que Whisper inventa ante el silencio.
- **Práctica:** la frase y lo oído pasan por el lector de VOICEVOX, así que cuenta el sonido y no la escritura. Por debajo del 30 % se considera conversación.
- **F8 y foco:** F8 solo funciona con la ventana enfocada. El atajo global lo crea Sebas en Ajustes con `rina escucha`, porque Rina no toca los ajustes del sistema.

**Limitaciones**

- **La práctica mide si se te entiende, no tu acento.** Whisper tiende a corregir hacia lo probable, así que puede ser generoso.
- **En práctica el micrófono solo entiende japonés:** las órdenes van por botones o por escrito.
- **Música por altavoces:** la cancelación de eco no la cubre y podría transcribirse. Con auriculares no afecta.
- **Primera instalación:** descarga el modelo, de 1,6 GB.

### Etapa 9 — Presencia

**Estado:** construida el 2026-10-31. La captura funcionó con AoE2 real: `rina mira` respondió en unos 10 s con un comentario correcto del menú. **Falta que Sebas confirme** que los clics atraviesan lo transparente.

- [x] Paso de clics en las zonas transparentes (`app/src/shape.ts`): la ventana toma la silueta de Rina, recalculada unas 3 veces por segundo y con 32 px de margen. Al entrar el cursor se abre entera para llegar a los botones, y también mientras Rina gesticula, habla, piensa o escucha, porque la silueta iba por detrás del cuerpo y lo cortaba en escalones.
- [x] Atajos: `rina alternar` muestra u oculta, y `rina mira` enseña la pantalla. Sebas los crea en Ajustes, como `rina escucha`.
- [x] Iniciativa propia con botón de silencio (`backend/core/initiative.py`, `persona/iniciativa.json`).
- [x] Comentarios con captura bajo pedido: «mira mi pantalla» o `rina mira`.
- [x] Uniforme alternativo: botón o «ponte el uniforme», recordado entre sesiones.

**Decisiones de implementación**

- **Iniciativa sin LLM:** saludo diario según la hora, aviso de madrugada, comentario si suena un artista favorito y charlas breves. Como máximo 8 al día, con 45 minutos entre charlas y al azar.
- **Cuándo calla:** en silencio, durante partidas o práctica, oculta, a menos de 5 minutos de conversar o si Sebas lleva más de 5 minutos sin usar teclado ni ratón (`GetIdletime` de GNOME).
- **El silencio calla lo no pedido:** los avisos de comandos y partidas se ven y se guardan, pero sin voz. Lo que Sebas pide siempre suena. «Silencio por 30 minutos» termina solo y sobrevive a un reinicio.
- **Captura:** nunca sin pedirla. `gnome-screenshot` escribe en una carpeta temporal, Claude (Sonnet) solo puede leer esa carpeta y esa carpeta se borra al terminar. Desde la Fase B queda una copia local en «Lo que vi». **La imagen sale del PC y puede contener cualquier cosa que haya en pantalla:** el filtro de secretos no funciona con imágenes.
- **Durante una partida:** la respuesta se oye, sin abrir el tablero sobre el juego.
- **Abrir con una partida en marcha:** Sebas abrió a Rina con Football Manager abierto y parecía no arrancar, porque se ocultaba al instante, y cada clic dejaba otra Rina invisible. Pulsar el icono ahora cuenta como pedir verla, igual que `rina show`, y solo puede haber una. Empezar un juego con Rina abierta la sigue ocultando; mientras se muestre en esa partida, conversar con ella carga a Gemma.
- **Cada traje es un PMX:** cambiar de ropa recarga la página, y con ello se vacía la lista de widgets.
- **`setShape` con lista vacía:** en X11 deja la ventana invisible, al contrario de lo que indica la documentación. Siempre se envía el rectángulo completo.

**Limitaciones**

- X informa la forma visible aplicada, pero **no pude comprobar con un clic real** que atraviese. Si da problemas, `RINA_NO_SHAPE=1` la desactiva.
- Los botones tardaron alrededor de un segundo en aparecer tras entrar el cursor.
- Un gesto brusco podría recortar el pelo entre actualizaciones de la silueta; el margen es de 10 unidades.
- El uniforme no tiene huesos de dedos ni algunas piezas con física.
- Comentarios en vivo durante la partida: no existen; solo hay captura a petición.

## 9. Estructura

```text
Rina-assitant/
├── app/                 # Electron y babylon-mmd
├── backend/             # FastAPI: core, llm, tts, stt, memory, tools, claude, discord_bot
├── persona/             # Guía de estilo, ejemplos y frases
├── config/              # Alias, voz, tablero, ligas y permisos
├── benchmarks/          # Pruebas de modelos
├── scripts/             # Utilidades, como la hoja del tablero
├── tests/
├── assets/              # Modelo y texturas; fuera de git
├── data/                # SQLite, registros, copias y bancos generados; fuera de git
├── plans/  docs/  reports/  research_notes/
└── README.md
```

Planes por área: [plan-aoe2.md](plan-aoe2.md) (Age of Empires II), [plan-discord.md](plan-discord.md) (música en Discord) y [plan-whatsapp.md](plan-whatsapp.md) (WhatsApp).

## 10. Riesgos

| Riesgo | Estrategia |
|---|---|
| `babylon-mmd` falla con el modelo o en Electron | Etapa 1 antes de construir más; Godot como alternativa |
| Figura flotante limitada en GNOME Wayland | Ventana normal como base; XWayland al final |
| El LLM rompe el personaje o repite frases | Ejemplos, bancos y lógica en código |
| Ollama cambia de comportamiento | Fijar versión; llama-server como alternativa |
| Límites de Max agotados | Delegar solo a pedido o una vez al día; un reporte de usuario sugiere que `-p` consume más |
| Cambios de Anthropic en el uso de `claude -p` | Revisar su documentación; degradar a local sin romper la conversación |
| Datos sensibles enviados a Claude | Filtro de secretos, sesiones privadas y carpeta aislada |
| API de Pear distinta en 3.12.0 | Probarla en la Etapa 7 y fijar la versión |
| Voz monótona que canse | Pruebas de escucha de sesiones largas y ajuste por oído |
| Licencias del avatar o de las voces | Uso privado, sin redistribuir, con créditos |
| Discord cambia su cifrado de voz o las normas de YouTube | Bot opcional: sin él, Rina funciona igual. Ver [plan-discord.md](plan-discord.md) |
| WhatsApp bloquea el número vinculado a Green API, o el tercero ve sus chats | Canal apagado por defecto, solo con un número secundario y sin datos en modo privado. Ver [plan-whatsapp.md](plan-whatsapp.md) |

## 11. Hoja de ruta

El plan original está completo. Esta es la propuesta de lo siguiente, en orden de prioridad. Las fases son independientes: cada una deja algo usable.

### Fase A — Cimientos

Lo menos vistoso y lo más urgente: hoy el proyecto no tiene ninguna copia de seguridad.

- [x] **Repositorio git privado:** `.gitignore` deja fuera el modelo, `data/`, los tokens y `docs/tablero-rina.html`, que lleva geometría del PMX.
- [x] **Registro en archivo:** `data/logs/rina.log`, hasta 5 archivos de 1 MB. De cada error guarda el tipo y dónde ocurrió, no su mensaje.
- [x] **Registro de lo que el backend no cubre:** con los mismos límites y permisos privados, `arranque.log` guarda los fallos de `scripts/rina.sh`, con aviso de `notify-send` si no hay terminal, y `ventana.log` los del proceso principal y el renderer de Electron. Los errores de consola se limitan a 30 por minuto y no guardan su texto. Falta: si el sistema mata el backend con la ventana abierta, no queda constancia.
- [x] **Copia automática de `data/rina.db`:** una diaria con la API de SQLite, en `data/backups/`, conservando 7. Lo borrado sigue en ellas hasta que caducan, y están en el mismo disco.
- [ ] **Pruebas pendientes de Sebas:** clics que atraviesan, velocidad de los botones y Lutris.
- [ ] **Medir la GPU con los widgets animados.**

### Fase B — Memoria que se puede ver

**Estado:** terminada el 2026-10-31. Se probó con la app real, datos de ejemplo, Gemma y VOICEVOX, y Sebas la probó y le gustó.

- [x] **Widget «Historial»:** conversaciones por día, de lo más reciente a lo más antiguo y por páginas de 20 mensajes (pedido de Sebas), con voz y subtítulos, y búsqueda FTS5 (`memory_fts`, `trigram` sin acentos; los términos de menos de tres caracteres usan `LIKE`). Los resúmenes siguen leyendo el día en orden cronológico.
- [x] **Widget «Lo que vi»:** capturas guardadas junto al comentario de Rina y la partida, en puntos y a tamaño real al pulsarlas.
- [x] **Reglas de las capturas:** solo las que Sebas pida, en `data/capturas/` con permisos privados; nada en modo privado; nunca entran en los resúmenes ni se reenvían; borrado individual y caducidad a los 30 días.
- [x] **Widget «Memoria»:** preferencias, resúmenes, música y tiempo jugado, con borrado.
- [x] **Que Rina lo use:** «¿qué me dijiste ayer de los mongoles?» responde buscando en el historial, y el código da las fechas (`backend/core/recall.py`).

**Decisiones de implementación**

- **«Con voz»:** el audio nunca se guarda, así que cada frase de Rina se sintetiza de nuevo al pulsar. Lo que Sebas dijo por micrófono solo existe como texto.
- **Lo privado se ve en el historial,** marcado, porque está en el disco y debe poder borrarse. No se usa para responder fuera del modo privado: esa respuesta podría acabar en un resumen.
- **Sin registro no se consulta al modelo:** es la forma segura de que no invente un recuerdo. En partida, Rina da la fecha y deja el historial en el tablero, sin cargar a Gemma.
- **Responder sobre el historial no abre el tablero:** el resultado queda en «Historial», ya filtrado.
- **«Borrar este día»** se lleva la conversación, su resumen y sus capturas. Borrar pide un segundo clic. La base usa `secure_delete` y un volcado del WAL, pero lo borrado sigue en las copias hasta que caducan.
- **Imagen de una captura:** su ruta lleva un identificador aleatorio que solo se entrega por el WebSocket, y el servidor exige el origen de la app.
- **Diagnóstico con Claude:** ahora tiene prohibido leer `data/`. Antes, un fallo de un comando de este proyecto le daba acceso a la conversación y los tokens.
- **Modo privado y captura:** no guarda nada, pero si Sebas pide mirar la pantalla, la imagen sí va a Claude. Es el comportamiento previo y se pide expresamente.

**Limitaciones**

- Los últimos 16 mensajes del prompt incluyen lo privado y los comentarios de capturas. Rina podría repetir algo de eso en una respuesta normal y, si no está en modo privado, esa respuesta sí podría entrar en un resumen. Ya ocurría con lo privado antes de esta fase.
- Las fechas se reconocen en expresiones comunes: «ayer», «el lunes», «hace 3 días», «la semana pasada», «el mes pasado». Una fecha exacta como «el 29 de octubre» no se reconoce.
- El comentario de una captura pasa a las copias de `rina.db`; la imagen, no.

### Fase B2 — Deportes

**Estado:** construida el 2026-10-31 y probada con la app real, datos reales de ESPN y Claude real. El aviso sonó solo con un partido real de Brighton y la clasificación de F1. **Falta que Sebas la pruebe.**

- [x] **Widget «Deportes»:** fútbol, NBA y F1 en un solo widget, con pestañas de tabla, líderes, partidos, calendario y noticias (`backend/core/sports.py`).
- [x] **«¿Cómo va la Premier?»:** abre la tabla con Rina diciendo quién manda y cómo va tu equipo.
- [x] **Mis equipos:** Sporting Cristal y Brighton por defecto, configurables por voz y en el widget.
- [x] **Fixture de todas las competiciones.**
- [x] **Noticias con Sonnet,** también de cada equipo, sin voz y guardadas 6 horas.
- [x] **Aviso diario:** solo si juega hoy o mañana, tras el saludo, y 30 minutos antes.

**Decisiones de implementación**

- **Fixture por equipo, no por liga:** por liga, el próximo partido de Brighton salía el 8 de noviembre; en realidad jugaba el 5 por la Conference League.
- **Sonnet para noticias:** se comparó con Codex (`gpt-6-sol`) en la misma búsqueda de Cristal. Ambos dieron noticias reales; Sonnet tardó 23 s con 5 imágenes de 5 y Codex, 142 s con 2 de 5, aunque su resumen era algo más completo. También cambió `news_model` para «noticias de X» dicho a Rina. La búsqueda general sigue en `search_model`, con Haiku.
- **La voz no nombra al rival:** VOICEVOX lee mal los nombres latinos. La voz dice el equipo en katakana y la hora; el subtítulo da el rival y la competición. Un equipo nuevo sin katakana se nombra como «el equipo que apoyas».
- **Sin destripar:** si el partido ya empezó o terminó al abrir, pregunta antes de dar el marcador.
- **Nombre ambiguo:** «Sporting» pregunta cuál, porque solo el nombre completo resuelve la duda.
- **Datos viejos antes que un error:** si ESPN falla, se muestra lo último conseguido, con caché de 30 s a 1 día según el dato.
- **Sin aviso de gol:** exigiría consultar ESPN constantemente durante el partido.
- **Barra compacta (revisión de Sebas):** la primera versión gastaba unos 190 px en el título y dos filas de ligas. Ahora son 57 px con Mis equipos, un desplegable de Fútbol, NBA y F1, más las pestañas, todo fijo al hacer scroll. Los encabezados de la tabla, con la conferencia, también quedan fijos.
- **Seguimientos (fallo que vio Sebas):** «y la NBA» llegaba a Gemma, que prometía mostrarlo sin poder hacerlo. Ahora el nombre de una liga, solo o tras «y», repite la vista de los últimos 10 minutos, y «y los partidos» cambia de pestaña. El prompt prohíbe a Gemma prometer acciones.
- **Música (fallos que vio Sebas):** «reproduce desde el inicio la canción que estoy escuchando» se buscaba en YouTube Music y cortaba la canción; «reproduce la canción anterior» puso una que se llamaba «…el Anterior», y «cambie la canción» o «pasa a la siguiente» recibían un «no puedo». Una lista de frases no basta con voz: `song_reference` mira el verbo y a qué se refiere, y un resultado sin parecido pregunta antes de sonar.
- **Saltar y quitar:** «salta dos canciones» equivale a pulsar Siguiente dos veces. «Quita las dos siguientes de la cola», o por título, no corta lo que suena; «esas dos canciones» son las que vienen, nunca la actual. Las posiciones se borran de atrás hacia adelante y se comprueba que Pear lo aplicó.
- **Teclas de prueba:** P, M, F y los números solo funcionan con `RINA_DEBUG_KEYS=1`. Antes, una «p» escrita fuera del cuadro cambiaba la pose y dejaba su nombre sobre Rina, como «feliz». Ahora lo que se escribe con Rina enfocada va al cuadro de texto.
- **Volver a una canción de la cola:** «vuelve a Sign» o «pon Sign» salta a su posición sin duplicarla. La ruta es `PATCH /api/v1/queue` con el índice en el cuerpo; `PATCH /api/v1/queue/{índice}` mueve la canción y desordenaría la lista. Probado con Pear simulado.

**Limitaciones**

- ESPN solo publica la tabla del torneo en curso de la Liga 1, no el acumulado. El widget lo indica.
- Solo se pueden seguir equipos de las ligas de `config/sports.json`.
- Si Rina se reinicia, una oferta «¿quieres el resultado?» sin contestar se pierde y no se repite.
- Las páginas de calendario de ESPN no son oficiales; el marcador en vivo de un partido en curso solo se probó con datos simulados, porque hoy no había ninguno de tus equipos jugando durante la prueba.

### Fase C — Compañera del día a día

**Estado:** construida el 2026-10-31. Probados con datos reales el marcador de ESPN con un partido ya jugado, la búsqueda de GTA 6 con Claude y la vista de Hoy con Pear real; el diseño, en navegador con el widget real. **Falta** ver un gol de verdad durante un partido y que Sebas lo pruebe.

- [x] **Widget «Hoy»:** partidos de tus equipos, canción, tiempo jugado ayer, próxima carrera, lanzamientos y pendientes (`backend/core/today.py`).
- [x] **Pendientes:** «apunta X», «ya hice X», «quita X de mis pendientes», también en el widget. No existían y Hoy los pedía.
- [x] **Aviso de gol de tus equipos:** con voz, sin consumir Claude, con final y marcador acumulado si estabas ausente.
- [x] **Seguimiento de lanzamientos:** «avísame cuando salga GTA 6» avisa si cambia la fecha, la víspera y el día (`backend/core/releases.py`).
- [x] **Bancos de comentarios para todos los juegos,** y estadísticas de partidas por juego (widget «Juegos»).

**Decisiones de implementación**

- **Órdenes de música con otras palabras (fallo que vio Sebas):** «ponle pausa a la canción» recibió «eso no puedo hacerlo». Se probó un conjunto de 91 frases y fallaban 38; ahora funcionan, salvo «otra» y «detente», que se dejan fuera porque también son conversación. «Silencio» sigue siendo el modo silencio de Rina. Además, un `|` sin agrupar en las reglas aceptaba frases por su comienzo: «pausa mi vida» pausaba la música.
- **Búsqueda que nunca empezó (fallo que vio Sebas):** «¿Y puedes investigar…?» no se reconoció por la «y», y Gemma copió del historial «Sí, voy a buscarlo». Parecía que el juego que se abrió después la había cancelado. Ahora «y», «oye», «entonces» y similares se ignoran al reconocer órdenes, y si Gemma promete buscar o tocar la música, el código sustituye la respuesta: no empezó nada y lo dice.
- **Sesión de Claude caducada (fallo que vio Sebas):** las búsquedas daban «no pude consultarlo» y el registro solo decía «código 1». El motivo real estaba en la salida JSON. Ahora Rina dice que la sesión caducó y cómo renovarla. También entiende «¿podrías buscar…?», que antes llegaba a Gemma y respondía «eso no puedo hacerlo».
- **Órdenes de música que Gemma prometía sin hacer (fallo que vio Sebas):** «Irina, pon volumen ochenta» y «ponle play a la canción actual» recibieron «Subiré el volumen» y «Voy a reproducirla», sin cambiar nada. Whisper a veces oye «Irina» o «Reina»: con coma se corrige en todas las órdenes. Una orden con volumen o play que nadie reconoce ya no llega a Gemma: Rina dice que no la entendió.
- **Botón «Volver al inicio» (fallo que vio Sebas):** pulsó el de Anterior creyendo que reiniciaba la canción. Ahora son dos botones, y este le quita la pausa, igual que la orden de voz.
- **«Música» fija en el menú (pedido de Sebas):** el reproductor solo aparecía si se pedía y desaparecía al reiniciar. Sin nada sonando muestra las últimas canciones, con «Poner», y los artistas de 30 días. Solo se vuelve a poner una canción ya escuchada: la app no decide qué suena. Una lectura fallida de Pear no quita lo que suena; dos seguidas, sí. Probado con Pear simulado, para no cortar la música de Sebas.
- **Hoy no se abre solo por la mañana:** es lo primero que muestra el tablero al abrirlo sin nada activo. Abrir el tablero entero cada mañana taparía a Rina sin pedirlo.
- **Hoy no destripa:** como aparece solo, un partido empezado o terminado sale sin marcador hasta que Sebas lo pida. La pestaña Fixture sí lo muestra, porque se abre a propósito.
- **Goles solo si ya sabe del partido:** si Rina avisó antes de empezar o aceptó el marcador. Se apagan con «no me avises de goles». Solo se consulta ESPN durante las 3 horas desde el inicio de un partido de sus equipos.
- **Ausente no recibe goles al vacío:** si lleva más de 5 minutos sin usar el PC, calla y al volver dice el marcador. Esto incluye ver un partido sin tocar el teclado.
- **Lanzamientos, una búsqueda al día como máximo:** cada 7 días por título, o cada 2 si sale en menos de un mes. Solo una fecha válida cambia lo guardado: que no aparezca no significa que la quitaran. Se olvida a los 7 días de salir.
- **Bancos:** uno cada hora, por cuota. A Claude solo le llega el nombre del juego y el carácter de Rina.
- **Ficha de partida (revisión de Sebas):** antes solo daba el tiempo y una semana. Ahora une portada, partida, hoy, semana, total, partidas, media, la más larga y 14 días, con una ficha por juego.
- **Portadas de Steam:** los juegos recientes dan 404 en la dirección clásica, y al fallar la imagen el contenido saltaba a la izquierda. Ahora la dirección sale de la API de la tienda, a la que solo llega el número del juego, y toda imagen va en un hueco de tamaño fijo (`artBox`).
- **Abrir juegos con voz:** Whisper escribe comas y palabras pegadas («Abre, Football Manager, 26», «Abrefootball Manager»). Se aceptan, y un título casi igual («Football Managear») vale si solo hay un candidato. Los títulos instalados se añaden a las pistas de Whisper. Un verbo mal oído («Abdi») sigue sin entenderse.

**Limitaciones**

- **Rumores:** la fecha depende de lo que Claude encuentre, aunque se le pide solo la oficial. Por eso muestra sus fuentes.
- **Gol:** ESPN puede tardar en publicarlo, y la consulta es cada minuto; el aviso puede llegar más tarde que la tele.

### Fase C2 — Age of Empires II

**Plan propio:** [plan-aoe2.md](plan-aoe2.md).

**Estado:** construida el 2026-10-31 y probada con datos reales. **Falta** que Sebas la pruebe en la app.

- [x] **Sección «AoE2»:** puntuación, civilizaciones, mapas, partidas y evolución, con logos y nombres reales del juego.
- [x] **Solo análisis:** usa la API pública del juego y lee sus archivos; no modifica nada ni interviene en la partida.

### Fase C3 — Avisos de Claude Code

**Estado:** construida el 2026-11-01 y probada con pruebas automáticas y con hooks reales disparándose. **Falta** reiniciar a Rina y oír un aviso real.

- [x] **Hooks globales** en `~/.claude/settings.json`: 29 eventos en segundo plano con `rina claude-hook` (`backend/core/claude_code.py`).
- [x] **`rina claude`:** sesiones activas y eventos recibidos.

**Decisiones de implementación**

- **«Todos los hooks» (pedido de Sebas):** todos los eventos se reciben, pero solo tres situaciones hablan. Si hablara con cada uno, diría algo por cada herramienta.
- **Eventos excluidos:** `WorktreeCreate` sustituye la creación con git y rompería los worktrees, y `WorktreeRemove` solo se dispara para los creados por ese hook. `MessageDisplay` se dispara por cada tramo de texto y `FileChanged` exige una lista de archivos.
- **Lista blanca en la CLI:** el evento trae el prompt y el contenido de los archivos. Solo salen del proceso los metadatos.
- **Permiso con 20 s de espera:** si Sebas está delante, aprueba y no hace falta la voz. La misma pregunta llega como `PermissionRequest` y `Notification`, y se avisa una vez.
- **Herramientas en paralelo:** solo cancela la espera el final de la misma herramienta, no el de otra.

### Fase C4 — Lo que viene: anime, calendario de juegos y ofertas

**Pedido de Sebas (2026-11-01):** calendario de próximos lanzamientos, descuentos de juegos, estrenos de la temporada con el día de cada capítulo, y las próximas temporadas.

**Estado:** construida el 2026-11-01. Comprobada contra AniList, Steam y CheapShark reales, y los widgets en el navegador con esos datos. Unida a `main` y usada por Sebas, que dio su visto bueno al aspecto. Ya hubo un aviso real de descuento (PEAK, el 2026-11-01). **Falta** oír uno real de capítulo.

- [x] **Anime:** semana día a día y temporadas actual y próximas, con la hora en su zona (`backend/tools/anime.py`, `backend/core/upcoming.py`).
- [x] **Calendario de juegos:** listas de próximos y más deseados de Steam, más Wikipedia si tiene contacto (`backend/tools/game_stores.py`).
- [x] **Ofertas:** biblioteca y lista de deseos propia, por voz y en el widget, con precios de Steam en soles y otras tiendas de CheapShark.
- [x] **Añadir sin adivinar** (revisión de Sebas: «nba 2k 27» fallaba y la caja añadía sin avisar): Rina busca. Si es claro, lo añade y abre el tablero; si no, pregunta con opciones y se responde por voz o con un clic. La caja solo busca: añadir siempre es un clic sobre el juego que se ve.
- [x] **Recordatorios:** `sigue X` y `deja de seguir X` para anime y juegos. Los lanzamientos reutilizan `ReleaseTracker`, sin duplicarlo: el calendario solo le entrega la fecha y evita gastar Claude.
- [x] **Avisos:** van a la cola `notices` y pasan por `InitiativeDirector`, igual que los de deportes: nunca en silencio ni en partida.
- [x] **Tablero:** widget Anime, pestañas Calendario y Ofertas en Juegos, y lo más cercano en Hoy. Imágenes en huecos fijos, filas vacías del mismo alto al cargar, y sin redibujar si los datos no cambian.
- [x] **Caché en disco** (`backend/tools/feeds.py`): el tablero abre con lo último, renueva por detrás y sobrevive a un reinicio y a una fuente caída.

**Decisiones:**

- **IsThereAnyDeal, descartado:** exige clave (403 comprobado) y CheapShark da otras tiendas y mínimo histórico sin ella.
- **Wikipedia, apagada por defecto:** bloqueó el cliente (403) y su política exige un contacto real en el `User-Agent`. No se disfraza de navegador ni se inventa un contacto, y el de Sebas no se envía sin que lo decida: lo pone él en `wikipedia_contact`, en `config/upcoming.json`. Por eso esa parte solo se probó con respuestas simuladas, a partir de filas reales de la página.
- **Solo la lista de deseos avisa de descuentos:** lo de la biblioteca ya es suyo. Se ve en el widget, sin interrumpir.
- **Sus gustos solo sugieren:** Rina menciona que hay temporada de Black Clover, pero no sigue nada sin que lo pida.
- **Una sola duda:** «sigue X» pregunta si es anime o juego solo cuando los dos se llaman exactamente así. En otro caso elige, y el subtítulo dice el título elegido.

**Límites:** los del [README](../README.md#anime-calendario-de-juegos-y-ofertas).

### Fase C5 — Órdenes por intención

**Estado:** primer corte construido el 2026-11-01 y medido con Gemma real y dobles de todo lo demás, y unido a `main`. **Falta** que Sebas lo pruebe con su voz y con Pear real.

**Por qué:** las reglas exigen conocer la frase. 38 de 91 frases de música fallaban, y Gemma prometía acciones que no podía hacer.

- [x] **Evaluación:** 593 frases más una segunda prueba ciega de 112 (`benchmarks/router/`), con variantes de Whisper, trampas y órdenes peligrosas. Las reglas corren con dobles que fallan si alguien intenta usar un servicio real.
- [x] **Segunda vía** (`backend/core/router.py`): las reglas siguen primero. Si ninguna reconoce la frase, o la regla solo iba a decir que no la entendió, Gemma elige de 10 herramientas y el código valida antes de llamar a las funciones de siempre.

**Medido** ([informe](../reports/Enrutador%20de%20%C3%B3rdenes.md)):

| | Reglas | Reglas + enrutador |
|---|---:|---:|
| Órdenes bien hechas (405) | 226 (55,8 %) | 391 (96,5 %) |
| No era orden y actuó sin preguntar (188) | 6 | 7 |
| Enrutador, p50 y p95 | — | 0,42 s y 0,57 s |
| Turno de conversación | 0,78 s | de 0,65 a 0,92 s más |

**Decisiones de implementación**

- **Dos llamadas, no una:** con `format`, Ollama nunca devuelve `tool_calls`. El enrutador va sin `format` y la conversación sigue igual, con el mismo `num_ctx` para no recargar el modelo.
- **Herramientas agrupadas:** el esquema JSON de intención tardó el doble y actuó por error más del doble de veces.
- **Falsos positivos:** el límite de 3 %, fijado antes de medir, se superó (6,0 % en el conjunto apartado y 4,2 % en la segunda prueba ciega). Se añadió la confirmación: actúa sin preguntar un 3,0 %, justo en el límite, y un 1,4 %.
- **«Pon X» pregunta primero al modelo (cambia lo decidido en la Etapa 7):** una lista de excepciones arregló las frases conocidas, pero 14 de 24 trampas nuevas seguían buscando música. «Pon Zombie» y «pon la mesa» se escriben igual. Con el modelo, en una prueba ciega nueva, los 20 títulos siguen bien y las trampas que actúan bajan de 18 a 2 de 18. «Algo de X», «la canción X», las partidas y Ollama caído siguen por la regla, y «vuelve a Sign» también, porque ahí el modelo se confunde.
- **Solo funciones existentes:** cada director tiene un `perform` con las mismas funciones que usan sus reglas, así que el enrutador no hace nada que una frase no pudiera hacer ya.
- **«No entendí» es lo último:** esa respuesta de las reglas ahora espera al enrutador (marca `unclear`).
- **Nunca:** en partida, porque cargaría a Gemma, ni en la práctica de japonés. Tampoco con logs pegados ni con más de 25 palabras.
- **Interruptor:** `"router": false` en `config/assistant.json`.

**Limitaciones**

- **La conversación es más lenta:** el primer audio pasaría, por estimación, de 1,0 a 1,3 s a unos 1,7 a 2,2 s. Falta medirlo y que Sebas diga si lo nota.
- **Un falso positivo puede cambiar la canción:** controlar Pear no pide confirmación. Ocurrió con «me gusta la canción anterior».
- **«Pon X» puede cargar a Gemma:** si estaba descargado, ocupa 8 GB de VRAM y tarda unos 4 s, sin medir en este caso. En partida no ocurre.
- **Quedan reglas amplias:** «cambia de tema» pasa de canción, «apunta bien cuando dispares» lo apunta y «los goleadores siempre se llevan la fama» abre los líderes.
- **Solo ve el último mensaje,** a propósito. Los seguimientos como «y la NBA» dependen de las reglas.
- **`PROMISED_ACTION` se queda** hasta comprobar en uso real que ya no hace falta.

### Fase D — Más presencia y personaje

- [x] **Movimiento propio del cuerpo** (`app/src/motion.ts`): reposo, gestos, estados, saludo y celebración, sin VMD de terceros ni rig nuevo: el PMX ya trae esqueleto, IK y física. Construido el 2026-10-31 y medido en los dos trajes; **falta que Sebas lo vea en la app real.**
  - **Prueba:** desde `app/`, `electron --ozone-platform=x11 . --smoke --motion` guarda `movimiento.json` y una captura de cada gesto. `RINA_MOTION_ONLY` filtra qué repetir y `RINA_WINDOW_STATE` elige traje y vista sin tocar los de Sebas.
  - **Hallazgos:** Babylon medía el tiempo entre vueltas del bucle, no entre dibujos: en una pantalla de 165 Hz con límite de 60 FPS, el cuerpo, la física y los VMD iban al 36 %. Además, en el torso y la cabeza la x negativa inclina hacia delante: las poses `feliz`, `timida`, `decidida`, `triste` y `sorpresa` la tenían al revés. Ambas cosas quedaron corregidas.
- [x] **Oculta con pantalla completa ajena:** si está fijada, se esconde mientras otra ventana ocupa la pantalla y vuelve al salir. Lo avisa una extensión de GNOME (`gnome-extension/`, `scripts/install_fullscreen_extension.sh`), porque desde XWayland no se ven las ventanas nativas. **Falta** instalarla y que Sebas la pruebe.
- [ ] **Animaciones VMD:** baile con música y otros momentos especiales. Exige transición suave y animaciones cuya licencia lo permita.
- [ ] **Más caras** en el tablero del modelo.
- [ ] **Evaluar conversaciones largas:** pendientes de la Etapa 3, como respuestas genéricas o nombres en letras latinas en la voz.
- [ ] **Práctica de japonés:** más frases, repaso espaciado y progreso por días.

### Fase D2 — Música en Discord

**Plan propio:** [plan-discord.md](plan-discord.md).

**Estado:** construida y probada por Sebas el 2026-11-01 en un servidor de prueba. **Falta** llevarla al servidor de sus amigos. Bot privado que transmite Pear a un canal de voz.

- [x] **Abrir y cerrar la app de Discord** (`backend/core/apps.py`): «sal de Discord» saca al bot y nunca cierra la app, donde Sebas puede estar en una llamada.
- [x] **Bot:** captura solo de Pear, comandos `/play` y otros, saludo y despedida con la voz de Rina.
- **Varias órdenes en una frase (fallo que vio Sebas):** «Pausa y sal del canal» solo sacó al bot: la primera regla que coincidía se quedaba con la frase. `core/compound.py` la separa si cada parte empieza por una acción, las ejecuta en orden y responde una sola vez. «Pon Simon y Garfunkel» sigue siendo una orden. Un título con conector seguido de un verbo, como «pon Sube y baja», se separaría por error.

### Fase D3 — WhatsApp

**Plan propio:** [plan-whatsapp.md](plan-whatsapp.md).

**Estado:** construida el 2026-11-01 y probada solo con un servidor simulado. Está apagada: **falta** que Sebas vincule su número secundario y la pruebe de verdad.

- [x] **Cliente de Green API** (`backend/tools/whatsapp.py`): envío y recepción por sondeo, sin webhook público.
- [x] **Avisos** (`backend/core/whatsapp.py`): comandos largos, resultados de Claude y goles, si Sebas lleva más de 5 minutos ausente.
- [x] **Consultas de solo lectura:** estado, Claude, Hoy y pendientes, solo desde su número.

### Fase E — Solo si hace falta

- whisper.cpp con Vulkan, si la latencia molesta.
- API deportiva con clave, si ESPN falla.
- Comentarios en vivo durante la partida: costosos en VRAM y en cuota de Claude.
- Grafo de memoria: solo si se cumple la condición de la sección 5.

**Orden recomendado:** A → B → C → D. La D2 y la D3 se adelantaron a pedido de Sebas.

**Principio del proyecto:** primero, una Rina que se sienta presente y hable como ella. Después, más capacidades.
