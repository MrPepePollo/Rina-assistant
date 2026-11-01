# Rina

**Compañera de escritorio que vive en tu PC:** un avatar 3D que habla japonés con subtítulos en español, te escucha, recuerda lo que hablaron y responde con un tablero de widgets. El modelo de lenguaje, la voz y el reconocimiento de voz corren en local.

<p align="center">
  <img src="docs/img/rina-cuerpo.png" alt="Rina de cuerpo entero sobre el escritorio, con un subtítulo en español y japonés" height="520">
  &nbsp;
  <img src="docs/img/tablero-partidos.png" alt="Rina-chan Board con marcadores de fútbol" width="560">
</p>

<p align="center">
  <img src="docs/img/caras.png" alt="Seis expresiones del tablero que Rina lleva en la cara" width="860">
</p>

## Qué hace

- **Conversa con personalidad propia:** responde con voz VOICEVOX sincronizada con la boca, y su cara cambia según lo que dice.
- **No se queda parada:** respira, mira alrededor y hace gestos; al hablar, pensar o escuchar, su cuerpo lo acompaña.
- **Te escucha:** pulsa para hablar con faster-whisper, sin guardar el audio.
- **Rina-chan Board:** tu día, deportes, anime por día y temporada, calendario de juegos, ofertas, lanzamientos, noticias, reproductor de música, tus partidas de Age of Empires II y tu tiempo de juego, dibujados en una matriz de puntos.
- **Acompaña tu día:** avisa cuando termina un comando largo o cuando Claude Code te necesita, detecta tus partidas y libera la VRAM mientras juegas.
- **Te entiende con tus palabras:** si ninguna regla reconoce la orden, Gemma elige de una lista cerrada de herramientas y el código la valida.
- **Práctica de japonés:** repites frases y te dice qué sonidos entendió.
- **Recuerda:** memoria en SQLite, con un resumen diario que Rina escribe en primera persona, modo privado y borrado a petición.
- **Música con tus amigos:** un bot privado transmite Pear a tu canal de voz de Discord, y ellos piden canciones con `/play`.
- **Desde el celular (opcional y apagado por defecto):** avisos por WhatsApp si no estás y consultas de solo lectura.

| | |
|---|---|
| ![Práctica de japonés en el tablero](docs/img/tablero-practica.png) | ![Reproductor de música en el tablero](docs/img/tablero-musica.png) |
| ![Tiempo de juego por día](docs/img/tablero-juego.png) | ![Cuenta atrás de un lanzamiento](docs/img/tablero-lanzamiento.png) |
| ![Capítulos de anime de un viernes, con su hora](docs/img/tablero-anime-semana.png) | ![Estrenos de anime de la próxima temporada](docs/img/tablero-anime-temporada.png) |
| ![Calendario de lanzamientos de juegos por mes](docs/img/tablero-calendario-juegos.png) | ![Ofertas y lista de deseos](docs/img/tablero-ofertas.png) |

<sub>Capturas de la interfaz real. Los partidos, canciones y estadísticas son datos de ejemplo. El anime, los lanzamientos y los precios son datos reales de AniList, Steam y CheapShark del 1 de noviembre de 2026, y la lista de deseos es de ejemplo.</sub>

## Cómo está hecho

```mermaid
flowchart LR
  subgraph PC["Tu PC"]
    App["Electron + babylon-mmd<br/>avatar y tablero"] <-->|WebSocket| Backend["FastAPI<br/>orquestador"]
    Backend --> LLM["Ollama + Gemma<br/>en la GPU"]
    Backend --> TTS["VOICEVOX<br/>voz"]
    Backend --> STT["faster-whisper<br/>micrófono"]
    Backend --> DB[("SQLite<br/>memoria")]
    Backend --> Pear["Pear<br/>música"]
    CLI["rina, hook de zsh<br/>y hooks de Claude Code"] --> Backend
  end
  Backend -.->|solo a pedido o una vez al día| Claude["Claude<br/>búsquedas y resúmenes"]
  Backend -.-> ESPN["ESPN<br/>marcadores"]
  Backend -.-> Feeds["AniList, Steam y CheapShark<br/>anime, juegos y ofertas"]
  Backend -.->|opcional y apagado| WhatsApp["Green API<br/>WhatsApp"]
  Pear -.->|solo el audio de Pear, vía PipeWire| Bot["Bot de Discord<br/>canal de voz"]
  Bot -.->|comandos de música| Pear
```

| Capa | Tecnología |
|---|---|
| Escritorio | Electron, TypeScript, Babylon.js y babylon-mmd |
| Backend | Python 3.13, FastAPI, SQLite |
| IA local | Ollama con Gemma, VOICEVOX, faster-whisper |
| IA en la nube | `claude -p`, sin herramientas de escritura y en una cola |
| Música en Discord | `discord.py` con cifrado de voz y PipeWire |
| Calidad | Más de 1900 pruebas con pytest, y TypeScript estricto |

Algunas decisiones que definen el proyecto:

- **La lógica está en el código, no en el modelo.** Fechas, marcadores y tiempos de juego los calcula el backend; el LLM solo les da voz.
- **Privacidad por diseño.** Los secretos se filtran antes de guardar o enviar texto, el modo privado queda fuera de los resúmenes y los registros no guardan conversaciones.
- **Barato en recursos.** El modelo se descarga de la VRAM durante las partidas y Whisper se libera si no se usa.

El plan completo está en [`plans/plan-rina.md`](plans/plan-rina.md), con planes propios para [Age of Empires II](plans/plan-aoe2.md), [Discord](plans/plan-discord.md) y [WhatsApp](plans/plan-whatsapp.md).

> Proyecto personal de fans, sin relación con los titulares de *Love Live!*. El modelo 3D no está en este repositorio porque su licencia prohíbe redistribuirlo; para ejecutar a Rina necesitas conseguirlo por tu cuenta.

## Requisitos

- Docker, `uv` y `pnpm`.
- [Modelo PMX de Rina](https://www.deviantart.com/schavel/art/MMD-Rina-Tennoji-TOKIMEKI-Runners-Uniform-DL-816435777) en la carpeta `_mmd_*`, fuera de git. Su licencia prohíbe redistribuirlo.

Una sola vez:

```bash
docker run -d --name rina-ollama --device /dev/kfd --device /dev/dri -v rina-ollama:/root/.ollama -p 127.0.0.1:11434:11434 ollama/ollama:rocm
docker exec rina-ollama ollama pull gemma4:12b-it-qat
docker run -d --name rina-voicevox --cpus=8 -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest
(cd backend && uv sync --python 3.13)
(cd app && pnpm install)
ln -sfn "$PWD/scripts/rina_cli.py" ~/.local/bin/rina
echo "source \"$PWD/scripts/rina.zsh\"" >> ~/.zshrc
```

La primera vez que uses el micrófono se descarga el modelo de voz, de 1,6 GB, en `data/models/`.

Para tener a Rina en el menú de aplicaciones, con su icono, ejecuta `scripts/install_desktop.sh`.

Las dos últimas líneas activan `rina` y el aviso de comandos largos en las terminales nuevas. Para deshacerlas, borra el enlace y esa línea de `~/.zshrc`.

## Uso

```bash
scripts/rina.sh
```

Arrastra a Rina para moverla. Al pasar el cursor aparecen los controles: vista de busto o cuerpo, tamaño, fijar y cerrar.

`Enter` envía, `Esc` cancela. Con `RINA_DEBUG_KEYS=1`, fuera del cuadro de texto: números para caras, `P` para poses, `M` para el saludo VMD y `F` para probar la física.

Rina se mueve sola: respira, cambia el peso de pierna, mira a su alrededor y, cada poco, hace un gesto suelto. Al abrir saluda, y su cuerpo acompaña lo que hace al hablar, pensar y escuchar. Es animación propia sobre el esqueleto del modelo, en los dos trajes.

**Varias órdenes a la vez:** `pausa y sal del canal` o `primero sube el volumen y luego salta esta canción`. Se ejecutan en el orden dicho y Rina responde una sola vez. Solo se separa si cada parte empieza por una acción, así que `pon Simon y Garfunkel` sigue siendo una orden; un título como `pon Sube y baja` se separaría por error. Mezclar una orden con conversación, como `pausa y cuéntame un chiste`, no se separa: dilo en dos mensajes.

### Comandos largos

Con Rina abierta, avisa de cualquier comando de más de un minuto, con duración y código de salida. No avisa si lo cancelas ni con programas interactivos (`config/commands.json`). `RINA_MIN_SECONDS` cambia el umbral.

```bash
rina run -- pnpm build
```

```bash
rina log build.log
```

`rina run` avisa siempre y guarda el final de la salida, para que puedas preguntarle «¿qué falló?». `rina log` le pasa un log; también acepta `comando | rina log`. Los secretos que el filtro reconoce se quitan antes de guardar el texto o dárselo al modelo.

### Juegos

Escríbele `abre age`, `lanza bg3` o `quiero jugar civ`. Los alias están en `config/games.json`. También cuenta las partidas que abras desde Steam o Lutris.

Durante la partida, Rina se oculta y libera la VRAM del modelo; vuelve al cerrar el juego y te dice cuánto jugaste. Responde preguntas como `¿cuánto jugué ayer?` o `¿cuánto jugué a age esta semana?`.

Si se queda oculta sin motivo:

```bash
rina show
```

La primera vez que abres un juego, Rina le pide a Claude sus comentarios en segundo plano, con el nombre del juego y su carácter, y los guarda en `data/comentarios/`.

### Claude

Las consultas salen del PC por tu suscripción y corren en segundo plano: puedes seguir conversando. El resultado aparece en el Rina-chan Board.

- `busca la última versión de Electron` o `¿qué noticias hay de Age of Empires?`: búsqueda con Haiku.
- `¿es verdad que…?` o `busca a fondo…`: búsqueda con Sonnet.
- `revisa el último error`: revisión con Sonnet, en solo lectura. Si un `rina run` falla, Rina lo ofrece y basta con decir `sí`.
- `cancela la búsqueda`: detiene la consulta en curso.

### Claude Code

Rina sigue tus sesiones de Claude Code con hooks en `~/.claude/settings.json`, y solo habla cuando te necesita:

| Pasa esto | Rina |
|---|---|
| Termina un turno de más de 60 s | Dice que acabó, el proyecto y cuánto tardó |
| Una pregunta o un permiso lleva 20 s sin respuesta | Avisa que Claude te espera |
| Claude se detiene por un error o por el límite de uso | Lo dice siempre |

Los tiempos están en `config/claude_code.json`. Respeta el silencio y no interrumpe tus partidas. Los demás eventos no hablan: solo actualizan lo que muestra este comando.

```bash
rina claude
```

Hay 29 eventos registrados. Quedan fuera cuatro: `WorktreeCreate` y `WorktreeRemove`, porque un hook sustituye la creación normal de worktrees; `MessageDisplay`, que se dispara por cada tramo de texto; y `FileChanged`, que necesita una lista de archivos que vigilar.

**Solo llegan metadatos:** evento, sesión, carpeta del proyecto, nombre de la herramienta y tipo de aviso o error. El prompt, las respuestas, los comandos y el contenido de los archivos no salen de `rina claude-hook`. Las consultas que Rina hace con `claude -p` no cargan estos hooks. Sin Rina abierta, el evento se descarta sin decir nada.

Para quitarlos, borra la clave `hooks` de `~/.claude/settings.json`.

### Hablarle a Rina

Mantén pulsado el botón del micrófono o `F8` mientras hablas, en español. Si Rina está hablando, se calla al pulsar. El micrófono solo se abre mientras lo mantienes, y el audio no se guarda.

Para usarlo sin que la ventana tenga el foco, crea un atajo en Ajustes → Teclado → Atajos personalizados con este comando. Una pulsación empieza a escuchar, y termina sola tras un silencio:

```bash
rina escucha
```

### Órdenes con tus palabras

No hace falta usar una frase exacta. Si ninguna regla reconoce lo que dijiste, Gemma elige de una lista cerrada: música, juegos, tablero, deportes, pendientes, recuerdos y búsqueda con Claude. El código comprueba cada elección antes de hacer nada:

- La herramienta debe existir, y los argumentos, salir de lo que dijiste. Un volumen que no dijiste o un juego que no tienes se descartan.
- Lo que saldría del PC o cambiaría tus pendientes pregunta antes: `¿Lo busco en internet? «…»`. Responde `sí` o `no`. Con cualquier otra frase, la pregunta se olvida.
- Gemma no puede ejecutar comandos, tocar archivos, cerrar Discord ni mirar tu pantalla: esas herramientas no existen para ella.
- Durante una partida o en la práctica de japonés no interviene.
- «Pon X», «toca X» o «quiero oír X» con un título suelto le preguntan primero, porque `pon Zombie` y `pon la mesa` se escriben igual. Con `pon algo de X` o `pon la canción X` no hace falta.

A cambio, un mensaje de conversación tarda entre 0,6 y 0,9 s más. Para apagarlo, pon `"router": false` en `config/assistant.json` y reinicia.

### Presencia

Los clics en las zonas transparentes llegan a lo que haya detrás; al pasar sobre Rina aparecen sus botones. Si esto da problemas, ábrela con `RINA_NO_SHAPE=1`.

Con «siempre visible» activo, Rina se oculta mientras otra ventana esté en pantalla completa y vuelve al salir. Para eso hace falta una extensión de GNOME: ejecuta `scripts/install_fullscreen_extension.sh` y vuelve a iniciar sesión. Pedirla con su icono o con `rina show` la muestra igualmente.

Rina habla de vez en cuando por su cuenta: como máximo 8 veces al día, y solo si estás presente. Para callarla usa el botón de silencio o escribe `silencio`, o `silencio por 30 minutos`; para volver, `puedes hablar`. El silencio solo afecta a lo que no pediste.

Escribe `ponte el uniforme` o `ponte el traje`, o usa el botón de ropa.

Estos comandos sirven como atajos en Ajustes → Teclado → Atajos personalizados, con la ruta completa `~/.local/bin/rina`, escribiendo tu carpeta personal en lugar de `~`:

```bash
rina alternar
```

```bash
rina mira
```

Rina se oculta al empezar una partida, pero **si pulsas su icono durante una partida, se muestra**. Pulsarlo con Rina abierta la trae al frente, sin abrir otra. `rina alternar` muestra u oculta a Rina. `rina mira`, igual que escribir `mira mi pantalla`, **envía una captura de toda tu pantalla a Claude**. El filtro de secretos no funciona con imágenes: úsalo solo si en pantalla no hay nada privado. Fuera del modo privado queda una copia local en el widget «Lo que vi», que nunca vuelve a salir del PC.

### Practicar japonés

Di o escribe `modo práctica`. Rina dice una frase y aparece en el tablero con su lectura y su significado. Mantén pulsado **Mantén pulsado y repite** y dila: verás qué sonidos entendió. También puedes pulsar **Escuchar**, **Más lento**, **Otra frase** o **Salir**. Si le escribes o dices otra cosa, conversa en japonés fácil. Mide si se te entiende, no tu acento.

### Rina-chan Board

Cuando pides información, Rina anuncia el tablero: la ventana se expande, el modelo se oculta y toda la interfaz pasa a mostrar los widgets. Abajo sigue el chat, y a un lado quedan los widgets recientes. Para volver con Rina, usa el botón o `Esc`.

- `¿Qué partidos hay hoy de la Premier?`, `resultados de la Liga 1 ayer`, `partidos de la Champions`, `¿cómo va el Chelsea?`: marcadores en vivo desde ESPN, sin Claude. Pulsa un partido para ver goles y racha.
- `¿Cuándo sale GTA 6?`: fecha con cuenta atrás y fuentes.
- `¿Qué noticias hay de Age of Empires?`: titulares con enlace.
- `¿Cómo voy en Age?`, `mis civilizaciones`, `¿cómo me va con los francos?`, `mis mapas de Age`, `¿cómo me fue en mi última partida?`: tu puntuación y tus partidas de Age of Empires II, con logos y nombres del juego. Solo lee la API pública y los archivos instalados.
- `¿Qué suena?` o `abre la música`: portada, progreso y controles conectados a Pear. También está fija en el menú como **Música**: si no suena nada, muestra lo último que escuchaste, con un botón para volver a ponerlo, y tus artistas de los últimos 30 días.
- `abre el tablero` y `cierra el tablero`, o el botón **Tablero** al pasar el cursor sobre Rina.

Las ligas están en `config/sports.json`, y tu perfil de Age of Empires II, en `config/aoe2.json`.

### Música

Requiere el API Server de Pear con Hostname `127.0.0.1`. La primera orden abre un diálogo en Pear para autorizar a Rina.

Escríbele `pon Dream On`, `ponme algo de Aerosmith`, `añade Crazy a la cola`, `pausa`, `siguiente`, `sube el volumen a 80` (de 0 a 100), `la anterior`, `salta dos canciones`, `vuelve a Sign`, `desde el inicio`, `quita las dos siguientes de la cola`, `quita Sign de la cola`, `volumen 30`, `¿qué suena?` o `¿qué escuché hoy?`. Si lo que encuentra no se parece a lo que pediste, pregunta antes de cambiar la canción. Registra lo que escuchas, salvo en modo privado o tras `pausa el registro`.

### Discord

`abre discord` y `cierra discord` abren y cierran la app. Rina solo dice que la cerró si comprueba que terminó; si ya estaba abierta, intenta traer su ventana al frente. `sal de discord` no cierra la app: saca al bot del canal.

**Bot de música.** Transmite lo que suena en Pear a un canal de voz. Es para un servidor privado de amigos, no para uso público.

| Quién | Cómo |
|---|---|
| **Tú, en Rina** | `entra al canal`, `sal del canal`, y tus órdenes de música de siempre, por voz o por texto |
| **Todos, en el chat del servidor** | `/play`, `/skip`, `/anterior`, `/pausa`, `/sigue`, `/ahora`, `/cola` |

`/play` acepta el nombre de una canción, con sugerencias mientras escribes, o un enlace de YouTube o YouTube Music; no acepta listas ni otros sitios. Las canciones pedidas suenan por orden de llegada, antes que la radio automática de Pear. Si lo que encuentra no se parece a lo pedido, responde que no la encontró.

Al entrar y al salir, Rina habla en el canal con una frase según la hora del PC y su frase del tablero, mientras la música baja (`persona/avisos_canal.json`). Si VOICEVOX falla, el bot entra y sale igual, sin hablar.

- **Te oyes dos veces** si estás en el mismo canal: por tus altavoces y por el bot. En Discord, haz clic derecho sobre el bot y baja a 0 **Volumen del usuario**; solo cambia para ti.
- **Se captura solo el audio de Pear**, nunca el del sistema: en el canal no se oyen tus notificaciones ni la voz que Rina usa contigo.
- **El bot no escucha el canal ni lee mensajes.** Tampoco tiene acceso a la memoria, los juegos ni el modelo de Rina.
- **Tus estadísticas:** lo que suena mientras transmite no cuenta en «tus artistas», pero las peticiones sí afectan tus recomendaciones de YouTube Music.
- **Sale solo** tras 5 minutos sin nadie en el canal, y si lo agregan a otro servidor, se va de ahí.
- **Necesita tu PC encendido,** con Rina y Pear abiertos. Las normas de YouTube no contemplan este uso.

**Configurarlo:**

1. En el [portal de desarrolladores](https://discord.com/developers/applications), crea una aplicación. En **Installation**, deja **Install Link** en **None** y solo **Instalación de servidor**. En **Bot**, desactiva **Public Bot**.
2. En **OAuth2 → URL Generator**, marca `bot` y `applications.commands`, y los permisos **Connect** y **Speak**. Abre la URL y elige tu servidor.
3. En **Bot**, pulsa **Reset Token** y guárdalo con este comando, sin pegarlo en ningún chat:

   ```bash
   (umask 077; read -rs "?Token: " t; print -r -- "$t" > data/discord.token)
   ```

4. Pon los ID de tu servidor y del canal de voz en `config/discord.json`, donde también está el volumen de la música.
5. Agrega a la descripción del bot el crédito `Voz: VOICEVOX:ナースロボ＿タイプＴ` y reinicia a Rina.

Sin `data/discord.token` no hay bot, y Rina funciona igual.

### WhatsApp

Canal opcional para el celular, con [Green API](https://green-api.com/en/docs/). **Viene apagado:** sin `data/whatsapp.json`, Rina no abre ninguna conexión y funciona igual. Solo trabaja mientras Rina esté abierta. El diseño y las fuentes están en [`plans/plan-whatsapp.md`](plans/plan-whatsapp.md).

> **Usa un número secundario y nunca vincules el tuyo.** Green API es una pasarela no oficial: **WhatsApp puede bloquear el número vinculado**. Además, **todo pasa por los servidores de un tercero**: Green API tiene acceso a los chats de esa cuenta, no solo a los de Rina. No uses ese número para nada más ni lo compartas.

**Avisos.** Si llevas más de 5 minutos sin tocar el teclado ni el ratón, recibes el subtítulo de estos avisos, tras pasar el filtro de secretos:

- Comandos largos.
- Resultados de Claude. Nunca sale el comentario de `rina mira`.
- Goles de los partidos de los que Rina ya te avisó. Si no se pudo enviar el gol, Rina te lo dice al volver.

No sale ningún aviso en modo privado, en silencio, durante una partida o si no se puede saber si estás. El límite es de 20 mensajes por hora, contando las respuestas.

**Consultas.** Escribe desde tu número al número vinculado:

| Mensaje | Respuesta |
|---|---|
| `estado` o `comandos` | Los últimos 5 comandos, sin su salida ni su carpeta |
| `claude` o `rina claude` | Las consultas en curso y el último resultado desde que abriste a Rina |
| `hoy` | El resumen de Hoy |
| `pendientes` | Tu lista de pendientes |

Cualquier otro mensaje tuyo recibe esa lista de opciones. Se compara con ella y nada más: **no llega al modelo ni a la memoria, no se repite y no puede ejecutar comandos ni escribir archivos**. Se descarta en silencio lo que venga de otro número o de un grupo, las notas de voz y los archivos, y los mensajes de más de 10 minutos. En modo privado Rina solo responde que está en ese modo.

**Activarlo:**

1. Si el número secundario es nuevo, deja pasar unos días antes de vincularlo. Green API recomienda calentarlo al menos 10 días.
2. En la [consola de Green API](https://console.green-api.com), crea una instancia y escanea el QR **con el teléfono del número secundario**. Green API pide mantenerlo encendido y con internet.
3. En los ajustes de la instancia, activa solo las notificaciones de mensajes entrantes y deja vacía la URL del webhook. Con una URL configurada, el sondeo devuelve error.
4. Crea el archivo de credenciales con permisos `600`, desde la raíz del repositorio. Rina no lo acepta con permisos más abiertos:

   ```bash
   install -m 600 /dev/null data/whatsapp.json
   ```

5. Escribe esto en el archivo. `owner` es **tu número personal**, el único que puede dar órdenes, con código de país:

   ```json
   {
     "api_url": "el apiUrl de la consola",
     "id_instance": "el idInstance de la consola",
     "api_token": "el apiTokenInstance de la consola",
     "owner": "tu número, con código de país",
     "notices": true,
     "orders": false
   }
   ```

6. Reinicia a Rina y prueba las etapas por separado: primero `notices`, y después `orders`.

Para apagarlo, pon `notices` y `orders` en `false` o borra el archivo, reinicia y cierra la sesión en WhatsApp, en **Dispositivos vinculados**.

Si Green API rechaza las credenciales, Rina detiene el canal hasta el siguiente reinicio. También lo detiene si el número vinculado resulta ser el de `owner`. Si tus mensajes no reciben respuesta y `data/logs/rina.log` dice `mensaje descartado de otro chat`, puede que tu cuenta llegue como `@lid` y no como `@c.us`; Rina la rechaza a propósito y el formato queda por revisar en la primera prueba real.

### Memoria

Una vez al día, Rina escribe con Claude su recuerdo del último día terminado, en primera persona y sin lo que digas en modo privado. Usa Sonnet con esfuerzo medio (`summary_model` y `summary_effort` en `config/claude.json`). Escribe `modo privado` para activarlo y `fin del modo privado` para salir; sigue activo tras reiniciar.

En el tablero hay tres widgets siempre a mano. También se abren con la voz o el chat:

| Widget | Órdenes | Qué contiene |
|---|---|---|
| **Historial** | `abre el historial`, `busca en el historial mongoles` | Conversaciones por día, de lo más reciente a lo más antiguo y por páginas de 20 mensajes, búsqueda y botón para volver a oír cada frase de Rina. El audio no se guarda: se sintetiza de nuevo. |
| **Lo que vi** | `¿qué viste?`, `muestra tus capturas` | Las capturas que pediste, con su comentario y la partida. Se guardan en `data/capturas/`, solo para tu usuario, y caducan a los 30 días (`captures_keep_days` en `config/assistant.json`). |
| **Memoria** | `abre tu memoria`, `¿qué recuerdas de mí?` | Preferencias, resúmenes, música y tiempo jugado. |

Cada cosa se borra desde su widget, con un segundo clic de confirmación. «Borrar este día» elimina la conversación, su resumen y sus capturas.

Rina también consulta el historial al preguntarle: `¿qué me dijiste ayer de los mongoles?`, `¿de qué hablamos la semana pasada?` o `¿cuándo hablamos de GTA 6?`. Las fechas las calcula el código y, si no hay registro, lo dice sin preguntar al modelo. Durante una partida responde con la fecha y deja el resultado en el tablero, sin cargar a Gemma.

**Lo que no sale del PC:** las capturas guardadas y los comentarios de Rina sobre ellas quedan fuera de los resúmenes de Claude y de las respuestas sobre el historial, igual que lo dicho en modo privado. El modo privado no guarda capturas, pero **si pides mirar la pantalla en modo privado, la imagen sí se envía a Claude**, porque lo pediste expresamente.

Con Rina abierta, también desde la terminal:

```bash
rina memoria
```

```bash
rina memoria borrar resumen 3
```

### Deportes

El widget **Deportes** del tablero reúne fútbol, NBA y F1, con datos de ESPN y sin gastar Claude ni Gemma. También responde por voz o chat:

| Pides | Rina muestra |
|---|---|
| `¿cómo va la Premier?`, `tabla de la Liga 1`, y luego `¿y la NBA?` | La clasificación, con tu equipo resaltado |
| `¿quién va de goleador?`, `máximo asistente de la Premier`, `rebotes de la NBA` | Los líderes |
| `cómo va la f1`, `¿cuándo es la próxima carrera?` | Pilotos y constructores, o el calendario con cuenta regresiva |
| `¿cuándo juega mi equipo?`, `fixture de Cristal` | Los próximos partidos en todas sus competiciones, no solo la liga |
| `noticias de mis equipos`, `noticias de la NBA` | Noticias buscadas con Claude Sonnet |

**Mis equipos:** vienen Sporting Cristal y Brighton. Cámbialos con `mi equipo es el Arsenal`, `ya no sigo a Brighton` o en la pestaña **Ajustar**. Solo se buscan equipos de las ligas de `config/sports.json`.

**Avisos:** tras el saludo del día, Rina te dice si un equipo tuyo juega hoy o mañana; si falta más, no dice nada. También recuerda el partido 30 minutos antes (`reminder_minutes`). Si abres cuando ya empezó o terminó, pregunta antes de decir el marcador, para no destriparte un partido. De la F1 avisa la clasificación y la carrera, no las prácticas. De la NBA no avisa: son demasiados partidos. Respeta el silencio y las partidas, y no consume ningún modelo.

Las noticias guardan el resultado 6 horas (`news_hours`) para no gastar cuota; **Buscar de nuevo** las actualiza. A Claude solo le llega el nombre del equipo o la liga. ESPN es una API pública no oficial, así que puede cambiar sin avisar: si falla, se usa lo último conseguido.

### Hoy y pendientes

El tablero abre en **Hoy**: tus partidos de hoy y mañana, pendientes, lo que suena, lo que jugaste ayer, la próxima carrera y los lanzamientos cercanos. Un partido empezado o terminado sale sin marcador, para no destriparlo. También responde a `¿qué hay hoy?`.

Pendientes: `apunta comprar café`, `ya hice comprar café`, `quita comprar café de mis pendientes`.

### Juegos y lanzamientos

El widget **Juegos** (`mis juegos`) muestra por juego el tiempo total, las partidas, la más larga y los últimos 14 días. Rina prepara comentarios para todos tus juegos, uno por hora (`bank_every_minutes`), y a Claude solo le llega el nombre del juego.

`avísame cuando salga GTA 6` lo vigila: Rina avisa si cambia la fecha, la víspera y el mismo día, y consulta a Claude como mucho una vez al día. `deja de seguir GTA 6` lo quita.

**Goles:** si Rina te avisó del partido o aceptaste el marcador, te dice los goles de tus equipos y el final. Apágalos con `no me avises de goles`.

### Anime, calendario de juegos y ofertas

Nada de esto gasta Claude ni Gemma, y ninguna de sus fuentes pide clave. Rina entiende el verbo y la referencia, no frases exactas.

<p align="center">
  <img src="docs/img/tablero-anime-semana.png" alt="Capítulos de anime de un viernes, con su hora" width="420">
  <img src="docs/img/tablero-ofertas.png" alt="Ofertas y lista de deseos" width="420">
</p>

**Anime** (widget fijo en el menú, con datos de AniList):

- `¿qué anime sale hoy?`, `qué capítulos salen el viernes`, `calendario de anime`: la semana día a día, con la hora de cada capítulo en tu zona. Lo que ya salió queda plegado al final.
- `anime de esta temporada`, `estrenos del próximo invierno`, `qué se estrena en verano`: la temporada, con día y hora si está en emisión, o lo que se sepa de su estreno si solo está anunciada.
- `¿cuándo sale el próximo capítulo de Black Clover?`: el día y la hora.
- `sigue Black Clover` y `deja de seguir Black Clover`, o la estrella: te avisa el día de cada capítulo y 30 minutos antes.

**Juegos** (pestañas **Calendario** y **Ofertas** del widget Juegos):

- `¿qué juegos salen este mes?`, `juegos de diciembre`, `próximos lanzamientos`: el calendario por meses, más lo que aún no tiene día.
- `sigue Football Manager 27`, o la estrella: si aún no sale, usa el seguimiento de lanzamientos de siempre, sin consultar a Claude porque la fecha ya está en el calendario. Si la fecha cambia, Rina lo avisa. Si tiene tienda, entra además en tu lista de deseos.
- `ofertas de mis juegos`, `¿está en oferta Civilization VII?`, `cuánto cuesta Hades`: precios de Steam en soles.
- `añade NBA 2K27 a mi lista de deseos`, `avísame si baja Hades`: Rina lo busca en Steam. Si es claro, lo añade y abre el tablero para que lo veas. Si hay varios o no está segura, pregunta con opciones en el widget: responde `el primero`, di su nombre o pulsa. Te avisa una vez por rebaja, y otra si baja más.
- En **Ofertas**, la caja busca mientras escribes y muestra portada y precio. Solo se añade lo que pulsas.

Los avisos respetan el silencio y las partidas: si llegan en mal momento, se dicen después, ese mismo día. Lo más cercano aparece también en **Hoy**. El país, los intervalos de consulta y tus gustos están en `config/upcoming.json`, y la última respuesta de cada fuente, en `data/cache/feeds`, así que el tablero abre al momento y, si una fuente cae, muestra lo último que consiguió.

**Fuentes elegidas:**

| Fuente | Para qué | Clave | Por qué |
| --- | --- | --- | --- |
| AniList (GraphQL) | Anime | No | Da temporada y calendario exacto. Ahora limita a 30 consultas por minuto; Rina guarda cada respuesta horas. |
| Búsqueda de la tienda de Steam | Calendario | No | Sus listas de próximos y de más deseados. No es una API documentada: si cambia, queda la caché. |
| Tienda de Steam | Precios | No | Da el precio real en tu país, en soles. |
| CheapShark | Otras tiendas y mínimo histórico | No | Cubre lo que aporta IsThereAnyDeal, sin clave. |
| Wikipedia | Juegos que no están en Steam | No, pero **apagada** | Exige un contacto real en cada consulta. Actívala con `wikipedia_contact` en `config/upcoming.json`: una dirección o un correo tuyos. |

IsThereAnyDeal se descartó porque exige clave (responde 403 sin ella) y CheapShark ya cubre esa necesidad.

**Límites:**

- Mientras Wikipedia siga apagada, el calendario no trae juegos solo de consola, como GTA VI. Para esos sigue valiendo `avísame cuando salga GTA 6`.
- La hora de un anime es la de su emisión en Japón: en Crunchyroll u otra plataforma puede salir más tarde.
- Las temporadas son las de Japón, por eso el widget muestra sus meses: el «verano» de AniList va de julio a septiembre, no es el de Lima.
- Si sigues un anime y termina, su siguiente temporada no se sigue sola: AniList la trata como otra serie. Tendrás que pedirla.
- Los precios de CheapShark están en dólares y son los de EE. UU.: orientan, pero no siempre valen en Perú, y a veces Steam Perú sale más barato.
- Las ofertas de tu biblioteca se ven en el widget, pero no avisan, porque esos juegos ya son tuyos. No se revisan sus DLC.
- Un juego de tu lista de deseos que no esté en Steam no se guarda: Rina no tiene de dónde sacar su precio.

## Registros y copias de seguridad

### Ver los registros

Hay un archivo por cada parte de Rina, en `data/logs/`, también si la abres desde el menú:

| Archivo | Qué registra |
|---|---|
| `arranque.log` | Lo que falla en `scripts/rina.sh`: `docker start`, `uv run`, `vite build`, servicios o `/health` que no responden y una ventana que termina con error. |
| `ventana.log` | Lo que falla en Electron: errores no controlados, procesos caídos (renderer o GPU), páginas que no cargan y errores de consola, hasta 30 por minuto. |
| `rina.log` | Lo que falla en el backend, una vez arrancado. |

Cada uno guarda hasta 5 archivos de 1 MB y borra los más viejos. Son privados: carpeta `700` y archivos `600`.

Si `scripts/rina.sh` falla al abrir desde el menú, también verás un aviso de escritorio; en una terminal, el fallo sale por stderr. Si falla `docker start`, `uv run` o `vite build`, Rina no abre. Si no responde un servicio o el backend tarda, avisa y abre igual, porque la ventana se conecta cuando el backend esté listo.

```bash
tail -n 50 data/logs/arranque.log data/logs/ventana.log data/logs/rina.log
```

Cada error indica su tipo y en qué archivo y línea ocurrió, pero no su mensaje: un error puede contener lo que dijiste. Los registros no guardan mensajes, subtítulos, transcripciones, salida de comandos ni tokens. De un error de consola solo queda el tipo, si es uno conocido, y su origen.

`arranque.log` guarda el código de salida: 127 significa que el programa no está en el `PATH`. Al abrir desde el menú, la salida del comando que falló no está en el registro, sino en el diario del sistema:

```bash
journalctl --user -e
```

No queda constancia si el sistema mata el backend con la ventana abierta. Tampoco de lo que falle antes de ejecutar `scripts/rina.sh`, como un error en `~/.zshrc`.

### Copias de la base de datos

Con Rina abierta, cada día se guarda una copia de `data/rina.db` en `data/backups/`, con el nombre `rina-AAAA-MM-DD.db`. Se conservan las últimas 7 (`backups_keep` en `config/assistant.json`).

- **Lo que borres sigue en las copias** hasta que caduquen, como máximo 7 copias después. Eso incluye `rina memoria borrar`, lo que borres en el tablero y lo dicho en modo privado.
- **Las imágenes de `data/capturas/` no se copian;** el texto de sus comentarios sí, porque está en la base de datos. Haz tu propia copia de esa carpeta si quieres conservarlas.
- **Las copias están en el mismo disco.** Protegen de un error o una base dañada, no de perder el disco. Para eso, guarda `data/backups/` en otro lugar.

### Restaurar una copia

Cierra a Rina, porque la base de datos no se debe cambiar con el backend abierto. Después, desde la raíz del proyecto, aparta la base actual:

```bash
mv data/rina.db data/rina.db.antes
```

Quita sus archivos auxiliares. Si quedaran, SQLite los aplicaría sobre la copia y podría dañarla:

```bash
rm -f data/rina.db-wal data/rina.db-shm
```

Copia la fecha que quieras:

```bash
install -m 600 data/backups/rina-2026-10-31.db data/rina.db
```

Al abrir a Rina de nuevo, todo vuelve a ese día. Cuando compruebes que está bien, puedes borrar `data/rina.db.antes`.

## Pruebas

```bash
(cd backend && uv run pytest -q)
```

```bash
(cd app && pnpm typecheck)
```

`pnpm smoke`, en `app/`, abre la app real un momento, recorre caras y poses, y guarda capturas y medidas en `app/smoke/`. Con el movimiento, desde `app/`:

```bash
pnpm exec electron --ozone-platform=x11 . --smoke --motion
```

Para comparar las reglas con el enrutador, con Ollama en marcha y sin tocar Pear, Discord ni Claude ([informe](reports/Enrutador%20de%20%C3%B3rdenes.md)):

```bash
(cd backend && uv run python ../benchmarks/router/bench.py --conjunto todo --integrado)
```

## Créditos

VOICEVOX:ナースロボ＿タイプＴ. Modelo: [MMD Rina Tennoji, TOKIMEKI Runners y uniforme](https://www.deviantart.com/schavel/art/MMD-Rina-Tennoji-TOKIMEKI-Runners-Uniform-DL-816435777), de KLab Inc., editado para MMD por schavel y extraído por RayFirefist. [Rina Tennoji](https://love-live.fandom.com/wiki/Rina) es un personaje de *Love Live! Nijigasaki High School Idol Club* © PROJECT Lovelive!. Las portadas de anime y juegos de las capturas pertenecen a sus titulares.
