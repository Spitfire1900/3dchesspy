# PyInstaller spec for a one-file 3dchesspy executable.
#
# Build with:  poetry run pyinstaller --noconfirm 3dchesspy.spec
#
# collect_all('ursina') pulls in Ursina's python modules, fonts and shaders.
# collect_dynamic_libs('panda3d') is the important bit: Panda3D dlopens its
# display (libpandagl) and audio (libp3openal_audio) plugins at runtime, so
# PyInstaller's static analysis never sees them and they must be added
# explicitly or the frozen app dies with "No graphics pipe is available".

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

datas = []
binaries = []
hiddenimports = []

for package in ('ursina', 'perlin', 'screeninfo'):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

# Panda3D: all compiled modules plus runtime-loaded plugin libraries and
# the built-in model/font data shipped in the wheel.
d, b, h = collect_all('panda3d')
datas += d
binaries += b
hiddenimports += h
binaries += collect_dynamic_libs('panda3d')
datas += collect_data_files('panda3d')

# The game's own textures (sky gradient, marble squares, floor).
datas += [('assets', 'assets')]

a = Analysis(
    ['src/chess3d/__main__.py'],
    pathex=['src'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='3dchesspy',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # GUI app: no terminal window
    disable_windowed_traceback=False,
)
