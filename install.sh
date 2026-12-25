#!/bin/sh
set -eu
cd "$(dirname "$0")"
cfg="$HOME/.config/syncthing-cable-switch"
dest="$HOME/.local/share/syncthing-cable-switch"
unit="$HOME/.config/systemd/user"
apps="$HOME/.local/share/applications"
if [ ! -f "$cfg/config.ini" ]; then
  install -Dm600 config.example.ini "$cfg/config.ini"
  echo "请先编辑 $cfg/config.ini 然后重新运行安装脚本。"
  exit 1
fi
/usr/bin/python3 switch.py --check
/usr/bin/python3 monitor.py --check
install -d "$dest" "$unit" "$apps"
install -m644 settings.py switch.py traffic.py monitor.py "$dest/"
install -m644 syncthing-cable-switch.service "$unit/"
cat > "$apps/local.syncthing.CableSwitch.desktop" <<DESKTOP
[Desktop Entry]
Name=Syncthing Cable Switch
Type=Application
Exec=/usr/bin/python3 "$dest/monitor.py"
Icon=folder-sync
Terminal=false
Categories=Network;
X-GNOME-UsesNotifications=true
DESKTOP
systemctl --user daemon-reload
systemctl --user enable syncthing-cable-switch.service
systemctl --user restart syncthing-cable-switch.service
systemctl --user is-active syncthing-cable-switch.service
