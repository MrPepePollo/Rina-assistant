# Rina — Música en Discord

Parte de la hoja de ruta de [plan-rina.md](plan-rina.md). Un bot privado que transmite lo que suena en Pear a un canal de voz de tu servidor de amigos (6 personas como máximo). No es para uso público.

**Estado:** etapas 1 a 4 construidas el 2026-11-01. Sebas las probó en un servidor de prueba (`test rina`, canal Sala): el audio y el saludo se oyen bien, `/play` deja la cola en orden, y las órdenes por voz y las compuestas funcionan. **Falta:** llevarlo al servidor de sus amigos, que ellos lo oigan y ver si el volumen de Pear cambia lo que oyen.

## 1. Objetivo

Dices «Rina, entra al canal» y el bot se une al canal de voz. Tus amigos oyen lo que suena en Pear y pueden pedir canciones con `/play`, sin nada instalado y sin que Rina pueda hacer nada más en tu PC.

**Fuera de alcance:** conversar con Rina en el canal, leer mensajes, escuchar o transcribir a la gente, descargar audio, otros servidores y controlar tu cuenta de Discord (silenciarte o avisos de menciones; eso sería otro trabajo, con RPC).

## 2. Lo que ya se comprobó

| Punto | Resultado |
|---|---|
| Cifrado de voz | Discord exige DAVE en voz y video desde marzo de 2026. Un bot sin soporte no puede entrar |
| Librería | `discord.py` lo soporta desde la 2.7.0, con `davey` incluido en el extra `voice`. Es Python, igual que el backend |
| En este PC | PipeWire 1.6.9, `pw-record` y `libopus` ya están instalados |
| Pear | Rina ya lo controla: buscar, encolar, pausar y saltar (`backend/tools/music.py`) |

| Captura | Solo llega Pear al grabador, tus altavoces siguen igual y al terminar no queda ningún enlace |
| Identificar a Pear | Pear, Rina y Discord se presentan como «Chromium»: se distingue por su árbol de procesos |
| Pausa | El bot sigue conectado y envía silencio; si la fuente devolviera vacío, Discord terminaría la transmisión |
| Cola de Pear | Trae unas 50 canciones de radio automática: «al final» haría esperar horas. Por eso se inserta tras la actual y se mueve detrás de las pedidas |

**Voz:** el bot no escucha el canal. Tus órdenes por voz van por el micrófono de Rina; tus amigos usan el chat.

## 3. Cómo funciona

```text
Pear ──► tus altavoces (como hoy)
  └────► pw-record ──► bot ──► canal de voz

/play, /skip… ──► bot ──► PearClient ──► Pear
```

- **Se captura solo la salida de Pear, nunca todo el sistema.** Capturar todo enviaría a tus amigos la voz de Rina, tus notificaciones y el propio Discord, con eco.
- **Un módulo aparte, `backend/discord_bot/`:** arranca solo si existe el token. Si falla, Rina sigue funcionando.
- **Sin acceso a Rina:** el bot solo recibe `PearClient`. No ve la memoria, los juegos ni el modelo.

## 4. Decisiones

| Tema | Decisión | Motivo |
|---|---|---|
| Quién controla | Cualquiera en tu servidor usa los comandos de música. Solo tú decides, desde Rina, cuándo entra o sale | Es un grupo de confianza, y el PC es tuyo |
| `/play` | Pone la canción en la cola, no corta la actual. Tus órdenes a Rina siguen igual | Evita que se corten entre todos |
| Búsqueda dudosa | Si el resultado no se parece a lo pedido, responde que no la encontró | Regla que ya usa Rina con la música |
| Tus estadísticas | Lo que suena mientras el bot transmite no cuenta en «tus artistas» ni en el registro | Las canciones de tus amigos no son tus gustos |
| Datos que recibe | Solo servidores y estados de voz, sin acceso al contenido de los mensajes | No necesita más |
| Token | En `data/discord.token`, con permisos 600. `data/` ya está fuera de git. Nunca en registros | Igual que el token de Pear |
| Servidor | Lista con tu único servidor; si lo agregan a otro, se sale | Cumple «solo para mis amigos» |
| Sin oyentes | Sale solo tras 5 minutos sin nadie en el canal | No transmite al vacío |

## 5. Comandos

| Comando | Acción |
|---|---|
| `/play <nombre o enlace>` | Añade a la cola y responde qué encontró. Al escribir sugiere canciones. Acepta enlaces de YouTube y YouTube Music; no listas ni otros sitios |
| `/skip`, `/anterior`, `/pausa`, `/sigue` | Controlan Pear |
| `/ahora` | Canción actual |
| `/cola` | Próximas canciones |

Desde Rina, por voz o texto: «entra al canal» y «sal del canal».

## 6. Etapas

### Etapa 0 — Preparación (la haces tú)

- [x] Crear la aplicación y el bot en el [portal de desarrolladores](https://discord.com/developers/applications), con **Public Bot desactivado**.
- [x] Invitarlo a tu servidor con los permisos Connect, Speak y `applications.commands`.
- [x] Guardar el token en `data/discord.token`. **No lo pegues en el chat.**
- [x] Pasar el ID del servidor y el del canal de voz.

### Etapa 1 — Audio

- [x] Capturar solo a Pear con `pw-record`, sin cambiar su volumen ni lo que oyes.
- [x] Comprobar que al grabador solo llega la salida de Pear, y grabar 6 s en local.
- [x] Conectar el bot al canal: Sebas lo oyó bien.
- [ ] Confirmar que un amigo oye sin cortes.

### Etapa 2 — Comandos

- [x] Comandos de la sección 5, limitados a tu servidor.
- [x] Pausa del registro de escucha mientras transmite.
- [x] Salida automática sin oyentes. La reconexión es la de `discord.py`, sin probar con un corte real.

**Listo:** Sebas pidió canciones y quedaron en orden. Falta que lo haga un amigo.

**Listo si:** un amigo pide una canción y suena después de la actual, y tus estadísticas no cambian.

### Etapa 3 — Rina

- [x] Órdenes «entra al canal» y «sal del canal», con la regla de no decirlo si no ocurrió.
- [ ] Indicador en el widget Música: no se construyó.

**Hecho:** funciona con las frases reales de Sebas. Sin probar de verdad: con Pear cerrado o sin internet, cubierto solo con dobles.

### Etapa 4 — La voz de Rina en el canal

- [x] Saludo al entrar y despedida al salir, según la hora del PC y con su frase del tablero (`persona/avisos_canal.json`). Las frases son fijas: nada viene de su memoria ni del modelo.
- [x] La música baja mientras habla. Si VOICEVOX falla, el bot entra y sale igual, sin hablar.
- [x] Sin despedida si sale por falta de oyentes o al cerrar Rina.
- [x] Oír en un canal real si la espera de 1,5 s al entrar basta para que no se corte el saludo: Sebas lo confirmó.
- [ ] Sebas pone el crédito en la descripción del bot: `Voz: VOICEVOX:ナースロボ＿タイプＴ` (sin confirmar).
- [ ] Anunciar cada canción: se decide después de usarlo, porque puede cansar rápido.

## 7. Riesgos

| Riesgo | Qué se hace |
|---|---|
| **Te oyes dos veces** si estás en el mismo canal: altavoces y bot, con retardo | En Discord, baja a 0 el volumen del bot solo para ti. No tocar el volumen de Pear |
| El volumen de Pear podría cambiar lo que oyen tus amigos | Se mide en la Etapa 1 |
| Las peticiones de tus amigos afectan tus recomendaciones de YouTube Music | Sin solución simple: se acepta o se usa otra cuenta en Pear |
| Si Pear reproduce anuncios, también se transmiten | Se acepta |
| Las normas de YouTube no contemplan este uso | Riesgo aceptado por Sebas: servidor privado y pequeño. No se descarga audio ni se hace público |
| Solo funciona con tu PC encendido | Limitación aceptada |
| Discord cambia DAVE o rompe la librería | Versión fijada en `uv.lock`; si falla, Rina sigue funcionando |

## 8. Órdenes compuestas

Al probarlo, «Pausa y sal del canal» solo sacó al bot: la primera regla que coincidía se quedaba con toda la frase. `backend/core/compound.py` la separa si cada parte empieza por una acción, ejecuta las órdenes en el orden dicho y responde una sola vez. Vale para todas las órdenes de Rina, no solo las de Discord. Lo que ninguna regla reconoce se dice («No entendí…») en lugar de pasar a Gemma, que prometería algo que no ocurre.

## 9. Cómo se prueba

- **Sin servicios reales:** dobles de Discord y Pear en `tests/test_discord_bot.py`, incluida la lista de servidores y la pausa del registro.
- **Con el canal real:** solo con Sebas presente y avisando antes, porque el bot es visible para todos.
- **Tu Discord no se toca:** el bot usa su propia cuenta, y ninguna prueba abre o cierra tu app de Discord.
