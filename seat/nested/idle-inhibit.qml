// Hold a Wayland idle inhibitor on the nested compositor.
// Omarchy idle uses IdleMonitor.respectInhibitors, so this keeps the nested
// screensaver and lock from starting during live testar runs.
// Do not use Gtk.Application.inhibit or org.freedesktop.ScreenSaver: the host
// shell owns that D-Bus name, and a nested GTK inhibit disables host idle.
import Quickshell
import Quickshell.Wayland
import QtQuick

FloatingWindow {
  id: win
  visible: true
  implicitWidth: 1
  implicitHeight: 1
  title: "omarchy-testar-idle-inhibit"
  color: "transparent"

  IdleInhibitor {
    window: win
    enabled: true
  }
}
