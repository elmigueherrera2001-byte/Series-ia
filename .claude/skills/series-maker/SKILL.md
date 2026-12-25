---
name: series-maker
description: Genera episodios verticales 1080x1920 a 30 fps (45-50 s, 6 escenas, 48-49 s) de la serie animada documental «Zonas Prohibidas» sobre supervivencia táctica en los lugares más peligrosos del mundo. Usa guiones en español con narración edge-tts (es-MX-JorgeNeural, rate +5%), ilustraciones 2D (graphic novel cartoon) con protagonista fijo, subtítulos de 2-3 palabras (faster-whisper + FFmpeg) con palabras de peligro y números resaltados, movimiento Ken Burns con FFmpeg, validación de audio y subida automática a Gofile con enlace en link.txt y git push. Úsala cuando el usuario pida un episodio/capítulo de la serie, un Short documental de supervivencia o continuar la serie.
---

# series-maker · «Zonas Prohibidas»

Serie animada documental de supervivencia táctica. Cada episodio visita un lugar
extremo/prohibido del mundo y se produce como Short vertical **1080x1920 @ 30 fps**
de **45–50 s** (por defecto 48 s; 49 s en el episodio 1), con **6 escenas exactas**.

## 1. Identidad y formato (fijo para toda la serie)

- **Idioma:** 100 % español (guion, voz y subtítulos).
- **Temática:** supervivencia táctica en los lugares más peligrosos y prohibidos del mundo, con equipo de filmación grabando en vivo (estilo documental).
- **Formato:** vertical 9:16, 1080x1920, 30 fps, H.264 + AAC, 45–50 s.

### Protagonista y estilo visual fijo (en TODAS las escenas)

- **Estilo:** `2D adventure graphic novel cartoon style, bold clean outlines, gritty dramatic lighting, high contrast, vertical 9:16 composition, no text on image`
- **Protagonista:** `A rugged male survivalist in his 30s with a short trimmed dark beard, wearing a classic navy blue New York Yankees baseball cap with white NY logo, an olive green tactical military jacket with patches, dark cargo pants, combat boots, and a heavy-duty black military survival backpack`

Estos dos textos están en `scripts/image_prompts.py` (`STYLE_PROMPT`, `HERO_PROMPT`).
`image_prompts.py episode.json` imprime el prompt final de cada escena (estilo + protagonista + escena).

### Imagen de referencia del protagonista (obligatoria en TODOS los capítulos)

- **Archivo fijo:** `.claude/skills/series-maker/assets/protagonista.png` (retrato de cuerpo entero del protagonista: gorra azul marino de los Yankees con logo NY blanco, barba corta oscura, chaqueta militar verde oliva con bolsillos y parches, camiseta oscura, pantalón cargo negro, botas tácticas y mochila negra táctica con tirantes).
- **Uso obligatorio:** en cada capítulo nuevo, todas las ilustraciones (escenas 1 a 6, miniaturas y arte promocional) deben usar esa imagen como **referencia visual del protagonista** (image-to-image / imagen de referencia del generador) y mantener su cara, proporciones y vestuario. No se describe un protagonista distinto.
- El prompt de cada escena la incluye como nota de referencia (`REFERENCE_NOTE` en `image_prompts.py`): «Use the attached reference image of the protagonist as his exact visual identity…».
- `image_prompts.py` muestra la ruta de la referencia junto a cada prompt; `--check-ref` comprueba que exista.
- `make_episode.py` se detiene con error si falta `assets/protagonista.png`. Para el arte dibujado en SVG (`html_to_png.py`), el personaje debe copiar el diseño de esa referencia.
- Este archivo es parte de la skill y no se modifica entre capítulos.

### Estructura obligatoria de cada episodio (6 escenas)

| # | Ventana por defecto | Contenido |
|---|---|---|
| 1 | 0–5 s | **Gancho + nivel de amenaza.** Llegada al lugar extremo. La narración dice el dato mortal y «Nivel de amenaza: X de 10». |
| 2 | 5–12 s | **El kit de 3 objetos.** Primer plano de la mochila negra táctica con los 3 objetos exactos. |
| 3 | 12–22 s | **El peligro real.** Qué mata en ese lugar (clima, fauna, gases, calor, terreno). |
| 4 | 22–32 s | **La prueba crítica.** Momento de mayor peligro. |
| 5 | 32–42 s | **Regla militar de supervivencia.** Acción exacta con uno de los objetos del kit. |
| 6 | 42–48 s | **Cierre y frase sello.** Sale de la zona, mira el horizonte y termina SIEMPRE con: «Un destino menos… seguimos en ruta.» (y conecta con el próximo lugar si se pide). |

Un episodio puede definir sus propias ventanas con `"windows": [[0,6],[6,13],[13,24],[24,34],[34,43],[43,49]]` (continuas, empiezan en 0, total 45–50 s). Si no hay `windows`, se usan las de la tabla.

### Audio y subtítulos

- **Voz:** `edge-tts` con `es-MX-JorgeNeural` y `rate="+5%"` (tono firme, serio, directo). Es el narrador por defecto; `pitch` `+0Hz`.
- Cada escena se coloca en su ventana exacta. Si la narración no cabe, se acelera con `atempo` (máx. 1.45, sin cambiar el tono); si sobra ventana, se rellena con silencio. El total es exacto (48 o 49 s).
- **Subtítulos:** `faster-whisper` con timestamps por palabra sobre el audio final → bloques de **2 a 3 palabras** → archivo **ASS** quemado con FFmpeg (libass).
  - Zona segura: centro-inferior, `MarginV=520` (por encima del 22 % inferior de 1920 px).
  - Fuente gruesa blanca (`DejaVu Sans` Bold, 54–92 px según longitud) con borde negro y sombra.
  - **Números** y **palabras de peligro** (`peligro`, `mortal`, `muerte`, `veneno`, `gas`, `tóxico`, `prohibido`, `amenaza`, `alarma`, `invisible`…) resaltados en **amarillo** o **rojo**; la frase sello también en amarillo.
  - HUD superior: `SERIE · LUGAR`, `CAP N`, y en los primeros segundos de la escena 1: `NIVEL DE AMENAZA · X/10`.

### Renderizado y entrega

- **Imágenes:** una ilustración 2D por escena (1080x1920). Opciones:
  1. Generador de imágenes con el prompt fijo (`image_prompts.py`).
  2. Dibujo SVG estilo graphic novel en HTML y rasterizado a PNG con `scripts/html_to_png.py` (así se hizo el EP01, `episodes/assets/ep01/escenas.html`).
- **FFmpeg:** movimiento Ken Burns suave por imagen (zoom in/out alternado de 12 % + paneo leve, sobre lienzo 2160x3840 → salida 1080x1920), cortes exactos en las ventanas, mezcla de audio, subtítulos ASS quemados, H.264 `veryfast` + AAC, `-movflags +faststart`, 30 fps.
- **Validación:** faster-whisper transcribe el MP4 final y lo compara con el guion.
- **Entrega:** subida a Gofile → enlace guardado **siempre** en `link.txt` → `git add link.txt && git commit && git push`.

## 2. Requisitos

```bash
pip3 install --user --break-system-packages edge-tts playwright faster-whisper requests
python3 -m playwright install chromium
ffmpeg -version          # necesita libx264, aac, zoompan, subtitles(libass), atempo
bash .claude/skills/series-maker/scripts/install_deps.sh   # solo si Chromium no arranca (sandbox sin root)
```

`scripts/env.py` configura `LD_LIBRARY_PATH` y fontconfig si existe `~/.local/chromium-deps`.

## 3. Archivos de la skill

```
.claude/skills/series-maker/
├── SKILL.md
├── scripts/
│   ├── make_episode.py     # pipeline completo del episodio
│   ├── tts.py              # narración edge-tts (Jorge +5%) + ventanas exactas
│   ├── subtitles.py        # faster-whisper → bloques 2–3 palabras → ASS con resaltados
│   ├── render.py           # FFmpeg: Ken Burns + audio + subtítulos
│   ├── image_prompts.py    # prompts fijos (estilo + protagonista) por escena
│   ├── html_to_png.py      # rasteriza escenas SVG/HTML a PNG 1080x1920
│   ├── validate_audio.py   # validación con faster-whisper
│   ├── upload_gofile.py    # Gofile + link.txt + git commit/push
│   ├── env.py              # entorno (Chromium, ffmpeg)
│   └── install_deps.sh
└── assets/
    └── protagonista.png    # referencia visual fija del protagonista (todos los capítulos)
```

Episodios reales en `episodes/` (p. ej. `episodes/ep01_naica.json` + `episodes/assets/ep01/`).

## 4. Flujo de trabajo

### Paso 1 · Escribir el episodio (`episodes/epNN_slug.json`)

```json
{
  "title": "La Cueva de los Cristales",
  "series": "Zonas Prohibidas",
  "episode": 1,
  "place": "Naica, Chihuahua, México",
  "threat": "9.9",
  "handle": "@series.ia",
  "windows": [[0, 6], [6, 13], [13, 24], [24, 34], [34, 43], [43, 49]],
  "scenes": [
    {
      "label": "Gancho + nivel de amenaza",
      "text": "Si entras aquí sin equipo, tus pulmones colapsan en diez minutos. Estamos en Naica, México. Nivel de amenaza: nueve punto nueve de diez.",
      "image": "assets/ep01/escena1.png",
      "image_prompt": "Dynamic documentary shot. The survivalist speaks directly into the camera lens in front of the steaming mouth of the underground mine…"
    }
  ]
}
```

Reglas del guion:

- **Exactamente 6 escenas** (`scenes`), cada una con `text`, `image` e `image_prompt`.
- Español directo, inmersivo, con presencia del equipo de filmación cuando aplique (camarógrafo, LED, cámara, lente empañado, «toma», «grabando»).
- La escena 1 dice el dato mortal y «Nivel de amenaza: X de 10» (`threat`).
- La escena 2 nombra los **3 objetos** exactos del kit.
- Las escenas 3–5 siguen la estructura (peligro real → prueba crítica → regla militar con uno de los objetos).
- La escena 6 contiene la frase sello exacta: «Un destino menos… seguimos en ruta.» (y opcionalmente «Próximo capítulo: …»).
- Ajusta las palabras al tiempo: ≈ 3,1 palabras/segundo a `+5%`. La ventana admite hasta ~0,25 s de margen; si sobra texto se acelera con `atempo` (máx. 1,45) y, si aún sobra, se recorta con aviso. Revisa las duraciones que imprime `tts.py`.
- `windows` opcional (6 pares continuos, inicio 0, total 45–50 s). Sin `windows`: `0-5-12-22-32-42-48`.

### Paso 2 · Ilustraciones (6 imágenes 1080x1920)

**Opción A · generador de imágenes:** imprime el prompt exacto de cada escena y úsalo tal cual (estilo + protagonista + escena). Adjunta **siempre** `.claude/skills/series-maker/assets/protagonista.png` como imagen de referencia del protagonista:

```bash
python3 .claude/skills/series-maker/scripts/image_prompts.py --check-ref
python3 .claude/skills/series-maker/scripts/image_prompts.py episodes/ep01_naica.json
python3 .claude/skills/series-maker/scripts/image_prompts.py episodes/ep01_naica.json --index 3
```

Aspecto 9:16 (1080x1920 recomendado). Cada imagen generada debe mostrar al mismo protagonista de `assets/protagonista.png`. Guarda cada resultado en la ruta `image` del JSON.

**Opción B · SVG estilo graphic novel:** dibuja las 6 escenas en un HTML (`episodes/assets/ep01/escenas.html`, 6 elementos con clase `scene`, 1080x1920) y rasterízalas:

```bash
python3 .claude/skills/series-maker/scripts/html_to_png.py \
  episodes/assets/ep01/escenas.html --out-dir episodes/assets/ep01 --prefix escena
```

Si falta alguna imagen, `make_episode.py` se detiene e imprime los prompts que faltan.

### Paso 3 · Generar el episodio (todo el pipeline)

```bash
python3 .claude/skills/series-maker/scripts/make_episode.py episodes/ep01_naica.json \
  --out-dir out --name ep01_naica
```

Pasos internos: validar → TTS (`work/<nombre>/audio.wav`, `timeline.json`) → subtítulos (`subs.ass`, `subs.json`) → FFmpeg (`out/<nombre>.mp4`) → validación (`validation.json`) → Gofile → `link.txt` → git commit + push.

Opciones:

| Opción | Efecto |
|---|---|
| `--no-upload` | Solo genera y valida el MP4 |
| `--no-git` / `--no-push` | No hacer commit / no hacer push de `link.txt` |
| `--skip-validation` / `--allow-failed-validation` | Omitir validación / subir aunque falle |
| `--subs-model tiny\|base\|small` | Modelo para los subtítulos (por defecto `base`) |
| `--whisper-model tiny\|base\|small` | Modelo para validar (por defecto `base`) |
| `--threshold 0.65` | Similitud mínima para aprobar |
| `--fps 30`, `--crf 19`, `--preset veryfast` | Ajustes de video |
| `--workdir DIR`, `--out-dir DIR`, `--name NOMBRE` | Rutas y nombre de salida |

Pasos sueltos:

```bash
S=.claude/skills/series-maker/scripts
python3 $S/tts.py episodes/ep01_naica.json --workdir work/ep01_naica
python3 $S/subtitles.py --audio work/ep01_naica/audio.wav --timeline work/ep01_naica/timeline.json --out work/ep01_naica/subs.ass
python3 $S/render.py --workdir work/ep01_naica --out out/ep01_naica.mp4
python3 $S/render.py --workdir work/ep01_naica --out out/ep01_naica.mp4 --preview 6.5 --preview-out out/preview.png
python3 $S/validate_audio.py out/ep01_naica.mp4 --timeline work/ep01_naica/timeline.json --model base
python3 $S/upload_gofile.py out/ep01_naica.mp4 --push --title "Zonas Prohibidas · La Cueva de los Cristales"
```

### Paso 4 · Revisar y corregir

- Comprueba con `ffprobe`: 1080x1920, 30 fps, H.264 + AAC, 48–49 s.
- Extrae cuadros (`render.py --preview T`) y mira que el protagonista, el lugar y los subtítulos se lean bien.
- La validación imprime similitud y transcripción; si falla, corrige guion/voces y repite antes de subir.
- Ajustes de estilo: subtítulos y resaltados en `subtitles.py` (`DANGER_WORDS`, `NUM_WORDS`, `PHRASE_WORDS`, `SAFE_MARGIN_V`, estilos ASS); Ken Burns en `render.py` (`ZOOM`, `_build_filters`); prompts fijos en `image_prompts.py`.

### Paso 5 · Gofile, `link.txt` y git

- `upload_gofile.py` sube sin token (invitado). Opcional: `GOFILE_TOKEN` y `GOFILE_FOLDER` como variables de entorno del proyecto.
- El enlace se guarda siempre en `link.txt` (una URL por línea, sin duplicados) en la raíz del proyecto.
- Después: `git add link.txt` → `git commit -m "link: …"` → `git push` (si falta upstream: `git push -u origin <rama>`). No usa force ni toca otros archivos.
- Si el push falla, el enlace queda guardado en `link.txt`; avisa al usuario y reintenta el push (en Freebuff usa la herramienta de git en la nube si hace falta).

## 5. Datos útiles de la serie

- **Episodio 1 — La Cueva de los Cristales (Naica, Chihuahua, México):** `episodes/ep01_naica.json`, ventanas `0-6-13-24-34-43-49` (49 s), amenaza 9.9/10, escenas SVG en `episodes/assets/ep01/`. Próximo capítulo anunciado: la isla de Brasil donde nadie tiene permitido pisar (Ilha da Queimada Grande).
- Para continuar la serie: copia el JSON anterior, cambia `title`, `episode`, `place`, `threat`, textos, `image_prompt` e imágenes; mantén la frase sello y los 3 objetos en la escena 2.

## 6. Checklist de verificación

- [ ] 6 escenas, ventanas continuas, total 45–50 s.
- [ ] Narración con `es-MX-JorgeNeural` a `+5%`; escena 1 con nivel de amenaza; escena 2 con 3 objetos; escena 6 con «Un destino menos… seguimos en ruta.»
- [ ] `assets/protagonista.png` existe y se usó como referencia del protagonista en las 6 ilustraciones.
- [ ] 6 ilustraciones 1080x1920 con el protagonista fijo (gorra Yankees azul marino, barba corta, chaqueta verde oliva, mochila negra).
- [ ] Subtítulos de 2–3 palabras en zona segura, blancos con borde negro, peligro/números en amarillo o rojo.
- [ ] MP4 1080x1920 @ 30 fps con Ken Burns, audio mezclado y subtítulos quemados.
- [ ] `validation.json` con `"ok": true`.
- [ ] `link.txt` con el enlace de Gofile y push realizado.
