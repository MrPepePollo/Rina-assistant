// Avisa cuando otra ventana entra en pantalla completa. Desde XWayland no se ven las ventanas nativas de Wayland
// y GNOME niega su lista de ventanas, así que lo cuenta la extensión de gnome-extension/. Sin ella, nunca hay aviso.
const { execFile, spawn } = require("node:child_process");

const NAME = "org.rina.Fullscreen";
const OBJECT = "/org/rina/Fullscreen";

function watchFullscreen(onChange) {
  let current = false;
  const read = () => {
    execFile("gdbus", ["call", "--session", "--dest", NAME, "--object-path", OBJECT, "--method", `${NAME}.IsActive`], { timeout: 2000 }, (error, stdout) => {
      const active = !error && stdout.includes("true");
      if (active !== current) {
        current = active;
        onChange(active);
      }
    });
  };
  // Cualquier línea es motivo para volver a preguntar: un cambio, o que la extensión aparezca o desaparezca.
  const monitor = spawn("stdbuf", ["-oL", "gdbus", "monitor", "--session", "--dest", NAME, "--object-path", OBJECT], { stdio: ["ignore", "pipe", "ignore"] });
  monitor.on("error", () => {});
  monitor.stdout.on("data", read);
  read();
  return () => monitor.kill();
}

module.exports = { watchFullscreen };
