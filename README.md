# Omarchy Backup & Dotfiles Freshness Plugin

A lightweight, non-blocking **backup and dotfiles freshness indicator** designed specifically for **Omarchy Linux**. It tracks when your configuration and system backups were last synced, alerts you when they become stale, and provides an instant keyboard-driven interactive TUI to inspect diffs and trigger backups.

---

## Features

- **Native Omarchy Bar Widget**: Quickshell QML widget (`BarWidget.qml`) that dynamically binds to your Omarchy theme colors (`Commons.Color.foreground`, `Commons.Color.accent`, `Commons.Color.urgent`).
- **Waybar Compatibility**: Includes Waybar module definition and CSS styling using `@define-color` variables for dual-bar support.
- **Interactive TUI**: Built in Python `curses` with zero external dependencies. Shows per-source status badges, details, uncommitted file counts, and allows launching backups or viewing git diffs with a single keystroke.
- **Zero Shell Freezes**: All queries run completely out-of-band via a background systemd user timer writing atomically to `$XDG_STATE_HOME/backup-freshness/status.json`. Network stalls or slow restic queries never hang your status bar.
- **Multiple Adapters**:
  - **Git / Dotfiles**: Tracks remote push timestamp, GNU Stow layouts, and uncommitted/unpushed changes.
  - **Restic & Borg**: Queries latest snapshot/archive timestamps, short IDs, and paths.
  - **Btrfs Snapshots**: Supports Snapper (`snapper list`), Btrbk, and subvolume directory scans.
  - **Rsync & Rclone**: Reads marker stamps and log file timestamps.
  - **Systemd Timers**: Checks `ExecMainExitTimestamp` and exit status of systemd backup units.
  - **Generic Touch File**: Tracks modification time of any success marker stamp.
- **Smart Stale Notifications**: Desktop alerts via `omarchy-notification-send` / `notify-send` edge-triggered on transitions to `stale` or `error` with an anti-spam latch.
- **Survives `omarchy update`**: All files reside strictly in user directories (`~/.config/` and `~/.local/state/`); nothing touches `/usr/share/omarchy/`.

---

## Architecture Overview

```
┌────────────────────────────────────────────────────────┐
│   Out-of-Band Collector (backup-freshness-check)       │
│   Runs via systemd timer or post-backup hook           │
│   Queries Git, Restic, Btrfs, Rsync, etc.              │
└───────────────────────────┬────────────────────────────┘
                            │ Atomic write
                            ▼
┌────────────────────────────────────────────────────────┐
│   State Cache (~/.local/state/backup-freshness/status) │
└─────────────┬────────────────────────────┬─────────────┘
              │ FileView (< 1ms)           │ Exec (< 5ms)
              ▼                            ▼
┌───────────────────────────┐ ┌──────────────────────────┐
│ Omarchy Quickshell Bar    │ │ Waybar Custom Module     │
│ BarWidget.qml             │ │ custom/backup-freshness  │
└─────────────┬─────────────┘ └────────────┬─────────────┘
              │ Click                      │ Click
              └──────────────┬─────────────┘
                             ▼
┌────────────────────────────────────────────────────────┐
│   Interactive Curses TUI (backup-freshness-tui)        │
│   [b] Run Backup   [d] Git Diff   [r] Refresh          │
└────────────────────────────────────────────────────────┘
```

---

## Installation

### 1. Install as an Omarchy Shell Plugin

From your terminal:

```bash
omarchy plugin add https://github.com/manish0467/omarchy-backup-freshness.git --enable
```

### 2. Enable the Background Checker Service

Run the included install script to install the systemd timer and generate the initial state:

```bash
~/.config/omarchy/plugins/manish0467.backup-freshness/scripts/install
```

This installs:
- Service: `~/.config/systemd/user/backup-freshness-check.service`
- Timer: `~/.config/systemd/user/backup-freshness-check.timer` (runs once on boot/restart to conserve battery)
- Default config: `~/.config/backup-freshness/config.toml`

### Removal

To remove the plugin:

```bash
~/.config/omarchy/plugins/manish0467.backup-freshness/scripts/uninstall
omarchy plugin remove manish0467.backup-freshness --yes
```

---

## Configuration

The configuration file lives at `~/.config/backup-freshness/config.toml`.

### Example 1: Dotfiles (GNU Stow + Git)

```toml
[defaults]
warning_after = "12h"    # Goes yellow/amber after 12h
stale_after = "24h"      # Goes red/urgent after 24h
notify_on_stale = true   # Send desktop alert once on stale transition

[[source]]
name = "dotfiles"
adapter = "git"
path = "~/dotfiles"
check_uncommitted = true
check_unpushed = true
backup_command = "omarchy-launch-floating-terminal-with-presentation 'cd ~/dotfiles && git status && gum confirm \"Commit and push changes?\" && git add -A && git commit -m \"sync dotfiles\" && git push'"
```

### Example 2: Restic Backup

```toml
[[source]]
name = "system-restic"
adapter = "restic"
repo = "/mnt/backup/restic"
password_file = "~/.config/restic/password"
warning_after = "1d"
stale_after = "3d"
backup_command = "systemctl --user start restic-backup.service"
```

### Example 3: Btrfs Snapshots (Snapper)

```toml
[[source]]
name = "btrfs-root"
adapter = "btrfs"
method = "snapper"
snapper_config = "root"
warning_after = "6h"
stale_after = "24h"
backup_command = "sudo snapper -c root create -d 'manual snapshot'"
```

### Example 4: Rsync / Rclone Sync Job

```toml
[[source]]
name = "cloud-documents"
adapter = "rclone"
marker_file = "~/.local/state/rclone-documents.done"
warning_after = "1d"
stale_after = "2d"
backup_command = "rclone sync ~/Documents remote:Documents && touch ~/.local/state/rclone-documents.done"
```

---

## Bar Integration

### For Omarchy Quickshell Bar

Once enabled with `omarchy plugin enable manish0467.backup-freshness right`, the widget appears in your status bar. You can position it using:

```bash
omarchy bar move manish0467.backup-freshness --section right
```

- **Left-Click**: Launches the floating interactive TUI.
- **Right-Click**: Triggers an immediate background check.
- **Hover**: Displays a detailed tooltip with each source's status and uncommitted changes.

### For Waybar

If you run Waybar, copy or include the module in your Waybar configuration:

1. Add `waybar/backup-freshness.jsonc` to your `~/.config/waybar/modules/`.
2. Add `"custom/backup-freshness"` to `modules-right` in `~/.config/waybar/modules/layout.jsonc`.
3. Append `waybar/backup-freshness.css` to `~/.config/waybar/style.css`.
4. Refresh Waybar with `pkill -SIGUSR2 waybar`.

---

## Omarchy Menu Extension

To access Backup Freshness actions from Omarchy's menu (Super+Space), copy the following snippet into `~/.config/omarchy/extensions/omarchy-menu.jsonc`:

```jsonc
{
  "backup-freshness": {
    "icon": "󰅐",
    "label": "Backup Freshness",
    "description": "Backup and dotfiles freshness status"
  },
  "backup-freshness.tui": {
    "icon": "󰘔",
    "label": "Open Interactive Status TUI",
    "action": "omarchy-launch-floating-terminal-with-presentation ~/.config/omarchy/plugins/manish0467.backup-freshness/bin/backup-freshness-tui"
  },
  "backup-freshness.check": {
    "icon": "󰑐",
    "label": "Run Freshness Check Now",
    "action": "systemctl --user start backup-freshness-check.service"
  }
}
```

---

## Interactive TUI Controls

Launch directly from the terminal with:

```bash
~/.config/omarchy/plugins/manish0467.backup-freshness/bin/backup-freshness-tui
```

| Key | Action |
|:---:|:---|
| `↑` / `k` | Move selection up |
| `↓` / `j` | Move selection down |
| `Enter` / `b` | Run configured backup command for selected source |
| `d` | View git diff / status for selected repository |
| `r` | Refresh status immediately |
| `c` | Open `config.toml` in `$EDITOR` |
| `q` / `Esc` | Exit TUI |

---

## Troubleshooting

1. **Verify plugin manifest**:
   ```bash
   omarchy plugin validate ~/.config/omarchy/plugins/manish0467.backup-freshness
   ```
2. **Inspect check output directly**:
   ```bash
   ~/.config/omarchy/plugins/manish0467.backup-freshness/bin/backup-freshness-check --dry-run --verbose
   ```
3. **View background timer logs**:
   ```bash
   journalctl --user -u backup-freshness-check.service -n 50 --no-pager
   ```
4. **Inspect Waybar JSON output**:
   ```bash
   ~/.config/omarchy/plugins/manish0467.backup-freshness/bin/backup-freshness-status waybar
   ```

---

## Test Plan & Verification

Run the automated test suite:

```bash
# Run unit & integration tests
~/.config/omarchy/plugins/manish0467.backup-freshness/tests/test_cli.sh

# Test UI states visually by simulating mock data
backup-freshness-check --mock all-ok     # Check turns green/normal
backup-freshness-check --mock warning    # Check turns amber/accent
backup-freshness-check --mock stale      # Check turns red/urgent
backup-freshness-check --mock error      # Check shows warning badge & error tooltip
backup-freshness-check                   # Returns to live machine status
```
