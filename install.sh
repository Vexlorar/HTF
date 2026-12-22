#!/data/data/com.termux/files/usr/bin/bash
set -e
mkdir -p "$HOME/eyes-app/out" "$HOME/.termux"
curl -fsSL "https://raw.githubusercontent.com/Vexlorar/HTF/main/ascii.py" -o "$HOME/eyes-app/ascii.py"
curl -fsSL "https://raw.githubusercontent.com/Vexlorar/HTF/main/eyes" -o "$PREFIX/bin/eyes" && chmod +x "$PREFIX/bin/eyes"
printf "fullscreen = true\nuse-fullscreen-workaround = true\nextra-keys = []\nhide-soft-keyboard-on-startup = true\n" > "$HOME/.termux/termux.properties"
termux-reload-settings
echo "Ready! Restart Termux and run: eyes play her_eyes"
