#!/bin/bash
# Abre el Carto-Visor y lo comparte con el equipo en tu link fijo de ngrok, con contraseña.
# Uso (en la terminal, desde la carpeta Cartovisor):   ./publicar.sh
# Para dejar de compartir: Ctrl + C (cierra el link y el visor).
cd "$(dirname "$0")" || exit 1
source .venv/bin/activate

if ! command -v ngrok >/dev/null 2>&1; then
  echo "Falta ngrok. Instálalo con:  brew install ngrok   (ver LEEME.md)"; exit 1
fi
if [ ! -f .clave_equipo ]; then
  read -r -s -p "Crea una contraseña para tu equipo: " C; echo
  printf '%s' "$C" > .clave_equipo; chmod 600 .clave_equipo
  echo "Guardada en .clave_equipo (no la subas al Drive)."
fi
export CARTOVISOR_CLAVE="$(cat .clave_equipo)"

# runOnSave: cuando guardas un cambio en el código, la página de todos se actualiza sola
streamlit run carto_visor.py --server.headless true --server.runOnSave true --server.port 8501 &
VISOR=$!
trap 'kill $VISOR 2>/dev/null' EXIT
sleep 4
echo ""
echo "Comparte el link que aparece en 'Forwarding' (https://...ngrok-free.dev) y la contraseña."
ngrok http 8501
