set -e
pkg install -y python git gh
[ -d "$HOME/storage" ] || termux-setup-storage
gh auth status >/dev/null 2>&1 || gh auth login -s workflow
gh auth setup-git
src="$(cd "$(dirname "$0")" && pwd)"; APP="$HOME/eyes-app"
mkdir -p "$APP"; cp -r "$src/." "$APP/"; cd "$APP"
git init -q -b main 2>/dev/null || true
git config user.name "$(gh api user -q .login)"
git config user.email "$(gh api user -q .login)@users.noreply.github.com"
git add ascii.py eyes setup.sh .github; git commit -qm "eyes" || true
git remote remove origin 2>/dev/null || true; git remote add origin https://github.com/Vexlorar/HTF.git; git push -u -f origin main
gh release view media >/dev/null 2>gh release view media >/dev/null 2>gh release view media >/dev/null 2>gh release create media --title media --notes "videos"1 || gh release create media --title media --notes "videos"1 || gh release create media --title media --notes "videos"1 || gh release create media --title media --notes "videos"
cp eyes "$PREFIX/bin/eyes"; chmod +x "$PREFIX/bin/eyes"
mkdir -p "$HOME/.termux"
grep -qs '^fullscreen' "$HOME/.termux/termux.properties" || echo "fullscreen = true" >> "$HOME/.termux/termux.properties"
termux-reload-settings
echo "সেটআপ শেষ। Termux একবার বন্ধ করে খুলুন।"
