#!/usr/bin/env bash
# Instala las dependencias del entorno para series-maker (sin root si hace falta).
#   1) Paquetes Python: edge-tts, playwright, faster-whisper, requests
#   2) Chromium de Playwright
#   3) Si no hay root: librerías del sistema y fuentes para Chromium en ~/.local/chromium-deps
set -euo pipefail

echo "[1/3] Paquetes Python…"
if pip3 install --user --break-system-packages edge-tts playwright faster-whisper requests 2>/dev/null; then
  :
else
  pip3 install --user edge-tts playwright faster-whisper requests
fi

echo "[2/3] Chromium de Playwright…"
python3 -m playwright install chromium

echo "[3/3] Comprobando que Chromium arranca…"
DEPS="$HOME/.local/chromium-deps"
try_launch() {
  python3 - <<'EOF'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"])
    pg = b.new_page(viewport={"width": 1080, "height": 1920})
    pg.goto("data:text/html,<h1 style='font-family:sans-serif'>ok</h1>")
    pg.screenshot(path="/tmp/_series_check.png")
    b.close()
EOF
}

if try_launch 2>/dev/null; then
  echo "Chromium funciona sin configuración extra."
  exit 0
fi

echo "Chromium necesita librerías/fuentes. Descargando .deb sin root en $DEPS…"
TMP="$(mktemp -d)"
mkdir -p "$TMP/lists/partial" "$TMP/cache/archives/partial" "$TMP/etc"
cp /etc/apt/sources.list.d/ubuntu.sources "$TMP/etc/" 2>/dev/null || true
APTO=(-o "Dir::State::lists=$TMP/lists" -o "Dir::Cache=$TMP/cache" -o "Dir::Etc::sourcelist=$TMP/etc/ubuntu.sources" -o "Dir::Etc::sourceparts=-" -o "Debug::NoLocking=1")
if [ ! -f "$TMP/etc/ubuntu.sources" ]; then
  echo "No se encontró /etc/apt/sources.list.d/ubuntu.sources (¿distribución no Ubuntu?). Instala manualmente las librerías de Chromium y fuentes." >&2
  exit 1
fi
apt-get "${APTO[@]}" update
apt-get "${APTO[@]}" -o APT::Get::Download-Only=true install -y \
  libnss3 libnspr4 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libxkbcommon0 libxcomposite1 \
  libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2t64 libx11-6 \
  libxcb1 libxext6 libdbus-1-3 libglib2.0-0t64 libatspi2.0-0t64 libxshmfence1 libdrm2 libexpat1 \
  libxau6 libxdmcp6 libxrender1 libxi6 libxtst6 libfontconfig1 libfreetype6 libpng16-16t64 \
  fontconfig fontconfig-config fonts-dejavu-core fonts-liberation fonts-noto-color-emoji

mkdir -p "$DEPS"
for f in "$TMP"/cache/archives/*.deb; do dpkg-deb -x "$f" "$DEPS"; done
mkdir -p "$DEPS/var/cache/fontconfig"

CONF="$DEPS/etc/fonts/fonts.conf"
sed -i "s#<dir>/usr/share/fonts</dir>#<dir>$DEPS/usr/share/fonts</dir><dir>$DEPS/usr/local/share/fonts</dir>#" "$CONF"
sed -i "s#<cachedir>/var/cache/fontconfig</cachedir>#<cachedir>$DEPS/var/cache/fontconfig</cachedir>#" "$CONF"
rm -rf "$TMP"

export LD_LIBRARY_PATH="$DEPS/usr/lib/x86_64-linux-gnu:$DEPS/usr/lib:$DEPS/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export FONTCONFIG_FILE="$CONF" FONTCONFIG_PATH="$DEPS/etc/fonts"
if try_launch 2>/dev/null; then
  echo "Chromium funciona con $DEPS (env.py lo configura automáticamente)."
else
  echo "Chromium sigue sin arrancar; revisa las librerías que falten con: ldd <chrome-headless-shell>" >&2
  exit 1
fi
