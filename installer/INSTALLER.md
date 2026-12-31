# Making Abyss-Setup.exe (installer + uninstaller)

The installer is built from the unchanged program. Result: `Abyss-Setup-1.0.0.exe` which installs to
`%LOCALAPPDATA%\Programs\Abyss` (no admin needed), adds a Start-menu entry, optional desktop shortcut and optional
"start with Windows", and registers a normal entry in **Settings > Apps > Installed apps** so people can uninstall it.
The uninstaller closes Abyss, removes everything it installed and the autostart entry, and asks whether to also delete
the saved data in `%APPDATA%\Abyss`.

## Option A - let GitHub build it for you (no tools needed on your PC)
1. On github.com create a NEW repository, e.g. `abyss-app` (your `ABYSS` repo holds the website - keep them separate).
2. Upload the contents of this project folder (including the hidden-looking `.github` folder). The web uploader accepts
   about 100 files per upload, so upload in 2-3 batches, or use **GitHub Desktop** (easier, no limit).
3. Open the **Actions** tab > **Build Windows installer** > **Run workflow**.
4. After ~10 minutes open the finished run and download the **Abyss-Setup** artifact (a zip containing the .exe).
5. To publish it as a normal release: create a tag, e.g. `v1.0.0`; the workflow attaches the .exe to a GitHub Release.
The workflow also runs the test suite on real Windows and reports the result - useful, since the program has not yet
been tested on Windows.

## Option B - build on your own PC
1. Run `scripts\install.bat` once.
2. Install **Inno Setup 6** from https://jrsoftware.org/isdl.php
3. Run `scripts\build_installer.bat`. Output: `dist_installer\Abyss-Setup-1.0.0.exe`.

## Good to know
* **SmartScreen / antivirus:** new unsigned programs trigger "Windows protected your PC" (click *More info > Run anyway*),
  and PyInstaller apps are sometimes flagged by antivirus. Removing this needs a code-signing certificate (paid).
  Tell users to download only from your site.
* **Size:** about 220 MB unpacked, roughly 80-100 MB as the installer.
* **Uninstall:** Settings > Apps > Installed apps > Abyss > Uninstall (or Start menu > Uninstall Abyss).
* **Updates:** run the new installer over the old one; it replaces the program and keeps user data.
* After you have the .exe, put it in the website's `downloads` folder, update the name in `server.py` (`FILE`) and the
  install steps on the page (they currently describe the Python route).

---
# The "Abyss + AI" installer (bundled local AI)

A second, large installer that includes an AI engine (Ollama) and a small model. After installing, Abyss starts the
engine itself and switches the AI on the first time, with no separate setup and no internet needed.

**How it behaves**
* The engine runs on a private port (11435) with its own model folder inside the Abyss install folder, so it never
  interferes with an Ollama the user may already have.
* Abyss starts it at launch and stops it on exit. On Windows it is also placed in a Job Object, so it is killed even if
  Abyss crashes. The uninstaller ends it too (`taskkill /T`) and deletes the `ai` folder.
* AI is switched on only the first time. If the user turns it off in Settings > AI, it stays off.
  "Use bundled AI engine" can be unticked in the same tab.
* Installing the AI version over the normal one (same app id) upgrades it in place; user data is kept.

**Building it (GitHub, no tools needed)** - repo `abyss-app` > Actions > **Build installers (normal + with AI)** > Run workflow.
The model defaults to `qwen2.5:1.5b` (about 1 GB, Apache-2.0). Use `qwen2.5:0.5b` for a smaller installer. The run takes
roughly 20-40 minutes and produces **both** `Abyss-Setup-1.0.0.exe` and `Abyss-AI-Setup-1.0.0.exe` as one artifact.

**Publishing:** GitHub Release files may be at most 2 GB. The workflow prints the installer sizes; if the AI one is over
2 GB re-run with the 0.5b model. AMD ROCm libraries are removed from the bundle to save about 0.5 GB (CPU and NVIDIA GPUs
still work; AMD GPUs use the CPU).

**Website:** upload `Abyss-AI-Setup-1.0.0.exe` to the same Release as the normal installer, then in Render add the
environment variable `AI_AVAILABLE` = `1`. A second "Download Abyss + AI" button then appears on the site.

**Licences:** the bundle contains `ai\LICENSES.txt`. Ollama is MIT; the default model is released under Apache-2.0.
If you choose a different model, check its licence allows redistribution (some, e.g. Llama, require attribution/terms).
