import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "alen.backup-freshness"

  readonly property string home: Quickshell.env("HOME") || ""
  readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || (home + "/.local/state")) + "/backup-freshness"
  readonly property string statusPath: stateDir + "/status.json"
  readonly property string pluginBinDir: home + "/.config/omarchy/plugins/alen.backup-freshness/bin"

  property var statusRecord: null
  property string worstState: "unknown"
  property string iconText: "\uf017" // Clock icon
  property string labelText: ""
  property string tooltipText: "Backup Freshness: not checked yet\nClick to open TUI, Right-click to refresh"

  visible: true
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  FileView {
    id: statusFile
    path: root.statusPath
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.parse(text())
    onLoadFailed: root.clear()
  }

  function reload() {
    statusFile.reload()
  }

  function clear() {
    root.statusRecord = null
    root.worstState = "unknown"
    root.labelText = ""
    root.iconText = "\uf059" // Question mark
    root.tooltipText = "Backup Freshness: status file not found\nClick to open TUI"
  }

  function parse(content) {
    var text = String(content || "")
    if (!text) {
      clear()
      return
    }

    try {
      var data = JSON.parse(text)
      root.statusRecord = data
      root.worstState = data.worst_state || "unknown"

      // Set icon based on state
      if (root.worstState === "error") {
        root.iconText = "\uf071" // Warning triangle
      } else if (root.worstState === "unknown") {
        root.iconText = "\uf059" // Question
      } else {
        root.iconText = "\uf017" // Clock
      }

      // Determine label text (oldest/worst age)
      var sources = data.sources || []
      var staleOrWarn = []
      for (var i = 0; i < sources.length; i++) {
        var st = sources[i].state
        if (st === "stale" || st === "error" || st === "warning") {
          staleOrWarn.push(sources[i])
        }
      }

      if (staleOrWarn.length > 0) {
        if (staleOrWarn[0].state === "error") {
          root.labelText = "err"
        } else {
          root.labelText = staleOrWarn[0].human_age || ""
        }
      } else if (sources.length > 0) {
        root.labelText = sources[0].human_age || ""
      } else {
        root.labelText = ""
      }

      // Build tooltip
      var lines = []
      lines.push("Backup Freshness: " + root.worstState.toUpperCase())
      for (var j = 0; j < sources.length; j++) {
        var s = sources[j]
        var line = "• " + s.name + " [" + s.state + "]: " + s.human_age
        if (s.detail) line += " (" + s.detail + ")"
        if (s.error) line += " ⚠ " + s.error
        lines.push(line)
      }
      lines.push("")
      lines.push("Click: Open Interactive TUI | Right-click: Refresh")
      root.tooltipText = lines.join("\n")

    } catch (e) {
      clear()
    }
  }

  function openTui() {
    if (root.bar) {
      root.bar.run("omarchy-launch-floating-terminal-with-presentation " + root.pluginBinDir + "/backup-freshness-tui")
    }
  }

  function refresh() {
    if (root.bar) {
      root.bar.run("systemctl --user start backup-freshness-check.service 2>/dev/null || " + root.pluginBinDir + "/backup-freshness-check")
    }
  }

  // Periodic poll to re-read relative age and catch file replaces
  Timer {
    interval: 60000
    running: true
    repeat: true
    onTriggered: root.reload()
  }

  Component.onCompleted: {
    reload()
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.iconText
    labelText: root.labelText
    slotSize: Style.bar.statusSlot
    tooltipText: root.tooltipText

    // Red/urgent when stale or in error state
    active: root.worstState === "stale" || root.worstState === "error"
    useActiveColor: true
    activeColor: Commons.Color.urgent

    // Amber/accent when warning; default foreground when ok
    foreground: root.worstState === "warning" ? Commons.Color.accent : Commons.Color.foreground

    onPressed: function(mouse) {
      if (mouse === Qt.RightButton) {
        root.refresh()
      } else {
        root.openTui()
      }
    }
  }
}
