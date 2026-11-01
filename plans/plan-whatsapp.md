# Rina — WhatsApp en el celular

Parte de la hoja de ruta de [plan-rina.md](plan-rina.md). Sebas recibe avisos en el celular cuando no está en el PC y le pregunta a Rina cosas de solo lectura, por WhatsApp y con [Green API](https://green-api.com/en/docs/).

**Estado:** etapas 1 a 3 construidas el 2026-11-01 y probadas solo con un servidor simulado. Nunca se llamó a la API real, no se envió ningún mensaje ni se vinculó ningún número. El canal está apagado. **Falta:** que Sebas lo active con su número secundario y lo pruebe de verdad. Los pasos están en el [README](../README.md#whatsapp).

## 1. Objetivo

- **Sin estar en el PC:** un comando largo terminó, Claude respondió o hubo un gol, y Sebas se entera en el celular.
- **Desde el celular:** `estado`, `claude`, `hoy` y `pendientes`.

**Fuera de alcance por ahora:** conversar con Gemma, ejecutar comandos, escribir pendientes, controlar música o juegos, audios y archivos, y grupos. Cada una de esas órdenes sería una decisión aparte, con su propia revisión de permisos.

## 2. Riesgos, sin suavizarlos

| Riesgo | Qué significa | Qué se hizo |
|---|---|---|
| **Bloqueo del número** | Green API no es la API oficial de WhatsApp, y WhatsApp puede bloquear el número vinculado. El proveedor dice que esa decisión no depende de su servicio, y ninguna recomendación la evita del todo | **Solo con un número secundario.** Sebas ya tiene uno. Si lo bloquean, su cuenta personal no se ve afectada |
| **Paso por un tercero** | Green API mantiene la sesión vinculada, así que tiene acceso a los chats de esa cuenta y no solo a los de Rina. Lo enviado y lo recibido pasa por sus servidores | No usar ese número para nada más. Solo salen subtítulos filtrados, nunca salidas de comandos, carpetas, capturas ni historial |
| **Conservación de datos** | Las notificaciones esperan hasta 24 horas en su cola. Su [política de privacidad](https://green-api.com/en/privacy-policy) habla de conservar datos personales mientras se use el servicio y hasta seis meses tras borrarlos. Su [acuerdo de usuario](https://green-api.com/en/user-agreement) se rige por las leyes de Kazajistán. La política puede estar desactualizada: conviene leer la vigente antes de activar | No enviar nada que no se aceptaría ver en un servidor ajeno. El modo privado corta el canal |
| **Texto entrante malicioso** | Cualquiera que conozca el número puede escribir, y un texto puede intentar dar instrucciones | Solo se atiende al número de Sebas y se compara con una lista cerrada. El texto no llega al modelo ni a la memoria |
| **Credenciales** | El token de la instancia va en la URL de cada petición: quien lo tenga controla la cuenta vinculada | Archivo con permisos `600` en `data/`, fuera de git. Rina rechaza permisos más abiertos. Los errores no llevan la URL y los registros omiten el texto de httpx |
| **Teléfono apagado** | Green API pide mantener el teléfono encendido y con internet | Si el canal falla, Rina sigue igual y reintenta cada minuto |

**Por qué no el número principal:** un bloqueo le quitaría su WhatsApp personal, y el tercero tendría acceso a todos sus chats. Si un mensaje muestra que el número vinculado es el de `owner`, Rina detiene el canal.

## 3. Lo que se comprobó en la documentación (2026-11-01)

| Método | Petición | Respuesta |
|---|---|---|
| [SendMessage](https://green-api.com/en/docs/api/sending/SendMessage/) | `POST {apiUrl}/waInstance{id}/sendMessage/{token}` con `chatId` y `message`, de hasta 20 000 caracteres | `idMessage`. Va a una cola con el retraso configurado en la instancia |
| [ReceiveNotification](https://green-api.com/en/docs/api/receiving/technology-http-api/ReceiveNotification/) | `GET {apiUrl}/waInstance{id}/receiveNotification/{token}?receiveTimeout=5..60` | `receiptId` y `body`, o una respuesta vacía si se agota la espera |
| [DeleteNotification](https://green-api.com/en/docs/api/receiving/technology-http-api/DeleteNotification/) | `DELETE {apiUrl}/waInstance{id}/deleteNotification/{token}/{receiptId}` | `result`. La siguiente notificación solo llega tras borrar la anterior |

| Punto | Resultado |
|---|---|
| [Identificadores](https://green-api.com/en/docs/api/chat-id/) | `{número}@c.us` para personas y `@g.us` para grupos. También existe `@lid`, generado por el sistema |
| [Formato del mensaje](https://green-api.com/en/docs/api/receiving/notifications-format/incoming-message/TextMessage/) | `typeWebhook`, `senderData.chatId`, `senderData.sender`, `timestamp` y `messageData.textMessageData.textMessage` |
| [Errores](https://green-api.com/en/docs/api/common-errors/) | 401 y 403: credenciales. 429: demasiadas peticiones. 466: límite del plan. 400: entre otros, instancia sin autorizar |
| [Límites](https://green-api.com/en/docs/api/ratelimiter/) | `sendMessage`, 50 por segundo. `receiveNotification` y `deleteNotification`, 100 por segundo. Muy por encima de este uso |
| [Plan Developer](https://green-api.com/en/docs/about-tariffs/) | Gratis: 1 instancia y 3 chats. Recibir y borrar no tienen cuota. Quien escriba al número ocupa uno de los 3 chats |
| [Protección del número](https://green-api.com/en/docs/faq/how-to-protect-number-from-ban/) | Para números nuevos: esperar 24 horas antes de vincular y calentarlo al menos 10 días. Está pensado para envíos masivos: aplicarlo a este uso personal es una deducción nuestra |

**Sin comprobar:** el comportamiento real contra la API, en especial si los mensajes de Sebas llegan como `@c.us` o como `@lid`. Si llegan como `@lid`, Rina los descarta y hay que decidir cómo aceptarlos sin abrir la puerta a otros.

## 4. Cómo funciona

```text
Aviso de Rina ──► deliver ──► ¿es de la lista? ──► cola de salida ──► ¿ausente, sin silencio ni privado? ──► SendMessage
Gol, sin Sebas ──► SportsDirector.tick ─────────────────────────────► ¿ausente, sin silencio ni privado? ──► SendMessage

ReceiveNotification ──► DeleteNotification ──► ¿de Sebas y reciente? ──► ¿de la lista? ──► respuesta ──► SendMessage
                                                    └── si no: se descarta en silencio
```

- **Dos módulos:** `backend/tools/whatsapp.py` habla con Green API y `backend/core/whatsapp.py` decide. El ajuste está en `config/whatsapp.json`, y las credenciales y la activación, en `data/whatsapp.json`.
- **Sin puertos abiertos:** se recibe por sondeo de larga duración. Nada de internet llega al PC.
- **Primero se confirma y después se atiende:** si falla la respuesta, la orden no se repite. Un mensaje se puede perder, pero no ejecutarse dos veces.
- **Los goles van aparte:** si Sebas no está, `InitiativeDirector.present` es falso y el gol nunca entra en la cola de avisos. `SportsDirector` se lo pasa al canal y solo lo marca como dicho si salió; si no, Rina lo dice al volver.
- **Se mantiene la regla contra destripes:** solo van goles de partidos de los que Rina ya avisó ese día, y solo tras el saludo del día.
- **Solo con Rina abierta:** al cerrar la ventana se detiene el backend. Lo que llegue mientras tanto espera en la cola de Green API hasta 24 horas, y se descarta por viejo.

## 5. Decisiones

| Decisión | Motivo |
|---|---|
| Activación en `data/whatsapp.json`, no en `config/` | Activarlo no deja cambios en git ni rompe las pruebas locales. Sin las claves `notices` y `orders`, sigue apagado |
| `owner` en `data/`, no en `config/` | Un número de teléfono es un dato personal y `config/` está en git |
| Si no se sabe la presencia, no sale nada | `idle_seconds` es `None` si GNOME no responde. Ante la duda, nada va a un tercero |
| Silencio: no salen avisos, pero sí responde a lo pedido | El silencio calla lo no pedido, igual que en el PC |
| Modo privado: no sale ningún dato, ni como respuesta | El modo privado promete que nada va a los resúmenes de Claude. Un tercero es aún más sensible |
| `rina claude` | Ese comando no existe en la línea de comandos. Se interpretó como consultas de Claude en curso y último resultado, solo en memoria |
| 20 mensajes por hora, contando las respuestas | Las ráfagas automáticas son una señal de riesgo, y una respuesta automática del teléfono de Sebas podría crear un bucle |
| Sin vista previa de enlaces | Los avisos no la necesitan, y así no se pide nada a las URL que aparezcan en un mensaje |

## 6. Etapas

- [x] **1. Cliente** con servidor simulado.
- [x] **2. Avisos:** `notices: true`.
- [x] **3. Consultas:** `orders: true`.
- [x] **4. Documentación** de riesgos y activación.
- [ ] **5. Prueba real:** la hace Sebas con su número secundario, primero `notices` y después `orders`. Hay que comprobar el formato `@c.us` o `@lid`, que un número ajeno no recibe respuesta, y que los registros siguen limpios.
- [ ] **Después, solo si hace falta:** escribir pendientes con confirmación, o conversar con Gemma. Exige decidir antes cómo evitar que un texto ajeno o reenviado actúe como orden.
