# Third-party software

LAN Mic Crosstalk Suppressor itself is under the MIT licence (see `LICENSE`).
The single-file `LanMicSuppressor.exe` built by `tools/build_exe.ps1` also
contains the software below. Versions are the ones pinned in
`requirements.txt` and `requirements-build.txt`; the licence column repeats
what each package declares in its own metadata.

| Component | Version | Licence | Project |
|---|---|---|---|
| Python runtime and standard library | 3.14 | PSF-2.0 | https://www.python.org |
| Tcl/Tk (used by tkinter) | bundled with Python | Tcl/Tk licence (BSD style) | https://www.tcl-lang.org |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://github.com/numpy/numpy |
| sounddevice | 0.5.6 | MIT | https://github.com/spatialaudio/python-sounddevice |
| PortAudio (DLL shipped inside sounddevice) | bundled | MIT | https://www.portaudio.com |
| cffi | 2.1.1 | MIT-0 | https://github.com/python-cffi/cffi |
| customtkinter | 6.0.0 | metadata says "Creative Commons Zero v1.0 Universal" in the licence field and "MIT License" in the classifier | https://customtkinter.tomschimansky.com |
| darkdetect | 0.8.0 | BSD-3-Clause | https://github.com/albertosottile/darkdetect |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| pystray | 0.19.5 | **LGPL-3.0** | https://github.com/moses-palmer/pystray |
| six | 1.17.0 | MIT | https://github.com/benjaminp/six |
| Pillow | 13.0.0 | MIT-CMU | https://github.com/python-pillow/Pillow |
| PyInstaller bootloader | 6.22.3 | GPL-2.0-or-later with the PyInstaller exception, which allows distributing the built program under any licence | https://pyinstaller.org |

## pystray (LGPL-3.0)

pystray is the only component here with a copyleft licence. It is used
unmodified. What that asks of anyone who passes the `.exe` on:

1. Keep this notice next to the `.exe` (the build script copies it into `dist/`).
2. Give the recipient the LGPL-3.0 and GPL-3.0 texts or a link to them:
   https://www.gnu.org/licenses/lgpl-3.0.html and https://www.gnu.org/licenses/gpl-3.0.html
3. Let the recipient run the program with a changed pystray. The complete
   source of this program and its build script are public, so a recipient can
   install a modified pystray into the virtual environment and run
   `tools/build_exe.ps1` again.

This file is a summary written by the project's contributors, not legal advice.
