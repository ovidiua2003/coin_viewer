# CoinViewer

Your coin and banknote collection as a 3D museum display.

```
coin_viewer/
├─ viewer/   Public website (GitHub Pages). Gallery + 3D detail view.
│  └─ js/viewer-core.js   The 3D renderer. The admin preview uses this same file.
├─ admin/    Local app on your PC: add photos, crop, identify, write history, publish.
└─ pages-workflow.yml   Move to .github/workflows/pages.yml (see setup). Publishes viewer/ to GitHub Pages.
```

Your original photos, settings and keys stay in `admin/` on your PC and are never committed
(see `.gitignore`). Only web-ready images go to your Google Cloud bucket, and only
`viewer/data/collection.json` changes in git when you publish.

---

## 1. One-time setup (Windows)

Settings go in `admin/config.toml`. Double-click `admin/start.bat` once to create it (or copy
`config.example.toml` to `config.toml` yourself); the app runs fine before the steps below are done,
and the status lights in its top bar show what is still missing.

### Python
Python 3.10 or newer. Check in a terminal: `py --version`. If missing, install from
python.org and tick "Add Python to PATH".

### Ollama (local AI)
Ollama is already on this PC. Download the vision model once (about 6 GB):

```
ollama pull qwen2.5vl:7b
```

On a PC without a strong graphics card use `qwen2.5vl:3b` or `gemma3:4b` instead,
and put that name in `admin/config.toml` (`vision_model` and `text_model`).

### Numista
Request a free API key at https://en.numista.com/api/ and paste it into `admin/config.toml`.

### Google Cloud bucket
1. **Make the bucket publicly readable**: Cloud Console > your bucket > Permissions >
   Grant access > principal `allUsers`, role **Storage Object Viewer**.
   (Only web-ready images are ever uploaded to it.)
2. **Allow the website to use the images in 3D (CORS)**. Create `cors.json`:
   ```json
   [{"origin": ["https://ovidiua2003.github.io/coin_viewer/", "http://localhost:8765", "http://127.0.0.1:8765"],
     "method": ["GET"], "responseHeader": ["Content-Type"], "maxAgeSeconds": 3600}]
   ```
   then run `gcloud storage buckets update gs://YOUR-BUCKET --cors-file=cors.json`.
3. **A key for the admin app**: IAM > Service accounts > create one (e.g. `coinviewer-admin`),
   then on the bucket grant it **Storage Object Admin**. In the service account: Keys >
   Add key > JSON. Save the file as `admin/gcs-key.json`.
4. Put the bucket name in `admin/config.toml` under `[gcs]`.

### GitHub repository and Pages
Before the first push, move `pages-workflow.yml` (in this folder) to `.github\workflows\pages.yml`
(create those two folders; I couldn't create a `.github` folder on your PC from here). It publishes the
`viewer` folder to GitHub Pages on every push.

Then, in this folder:
```
git init -b main
git add .
git commit -m "CoinViewer"
git remote add origin https://github.com/YOUR-GITHUB-NAME/coin_viewer.git
git push -u origin main
```
On GitHub: repository Settings > Pages > Source: **GitHub Actions**. The site appears at
`https://YOUR-GITHUB-NAME.github.io/coin_viewer/` a minute after each push.
(On a free GitHub plan the repository must be public; nothing private is in it.)

---

## 2. Daily use

Double-click `admin/start.bat`. The first run creates a Python environment and installs
packages (a few minutes); later runs start in seconds. The admin opens at http://localhost:8765.

1. **Add coin / Add banknote**: one photo per side, or one photo with both sides in it.
2. **Photos and cropping**: the piece is found automatically. Drag the outline to fix it,
   turn the angle until the yellow marker points to the top of the design, press **Apply**.
   Use **Swap front and back** if they came out the wrong way round.
3. **Identify with AI**: the local model reads the legends; Numista is searched and the
   likely matches are shown. **Use this** fills in the details. If nothing fits, search
   Numista yourself or type the details in.
4. **History text > Draft with AI**: writes a short label from the Numista entry and
   Wikipedia, with sources. Read it and correct it; visitors will see it.
5. **3D preview**: exactly what visitors will see. Adjust relief (negative inverts it),
   metal, edge, thickness, flip style (Numista's "coin"/"medal" alignment is applied
   automatically when you pick a match).
6. Tick **Show on the public site**, then **Publish changes** (top right). Images are
   uploaded, `collection.json` is updated and pushed; the site updates within minutes.

**Preview site** shows the full public site locally with all items, published or not.

### Photographing with your phone
Press **Phone** in the admin's top bar. Scan the QR code with your phone (same Wi-Fi as the PC)
and enter the PIN shown. On the phone: pick Coin or Banknote, tap **Front** and take the photo. A crop
screen opens: drag and pinch so the coin fills the circle (or the note fills the frame), then **Use crop**.
Do the same for **Back**, then **Upload**. The photos go straight to the PC, where the exact outline is
found automatically, and the phone is ready for the next piece (**Undo** removes the last upload). Identify, check and publish later on the PC as usual.

- The phone can only add new pieces, and undo ones it captured in the last hour; the full admin opens only on the PC.
- Set your own PIN in `admin/config.toml` under `[phone]`, or leave it empty for a random one.
- If the phone can't connect: Windows Firewall must allow Python on **private** networks
  (Windows asks the first time), and your home Wi-Fi should be set as a private network.

### Photo tips
- Plain, matte background in a colour that contrasts with the piece (grey card for copper,
  dark cloth for silver).
- Soft, even light from two sides; avoid a hard flash on shiny coins.
- Shoot straight down, filling most of the frame. A flatbed scanner is ideal for banknotes.

---

## 3. Good to know
- **Backups**: copy `admin/data/` (your originals and all item data) somewhere safe.
- **Deleted items** move to `admin/data/trash/` and leave the site on the next publish.
- **Relief** is estimated from light and shadow in your photo. It looks convincing on most
  coins; for coins where the raised parts are darker than the field, use a negative relief.
- **Settings** live in `admin/config.toml`: site title and subtitle, history language
  (`language = "ro"` for Romanian texts and Romanian Wikipedia), model names.
