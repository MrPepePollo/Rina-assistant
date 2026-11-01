// Rina corre en XWayland y GNOME no le deja ver las demás ventanas: esta extensión solo le dice si hay alguna en pantalla completa.
import Gio from "gi://Gio";
import { Extension } from "resource:///org/gnome/shell/extensions/extension.js";

const NAME = "org.rina.Fullscreen";
const OBJECT = "/org/rina/Fullscreen";
const INTERFACE = `<node>
  <interface name="${NAME}">
    <method name="IsActive"><arg type="b" direction="out"/></method>
    <signal name="Changed"/>
  </interface>
</node>`;

export default class RinaFullscreen extends Extension {
  enable() {
    this._service = Gio.DBusExportedObject.wrapJSObject(INTERFACE, this);
    this._service.export(Gio.DBus.session, OBJECT);
    this._owner = Gio.bus_own_name_on_connection(Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    this._changed = global.display.connect("in-fullscreen-changed", () => this._service.emit_signal("Changed", null));
  }

  disable() {
    global.display.disconnect(this._changed);
    Gio.bus_unown_name(this._owner);
    this._service.unexport();
    this._service = null;
  }

  IsActive() {
    const display = global.display;
    for (let monitor = 0; monitor < display.get_n_monitors(); monitor++) {
      if (display.get_monitor_in_fullscreen(monitor)) return true;
    }
    return false;
  }
}
