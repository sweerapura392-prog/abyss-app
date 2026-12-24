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
