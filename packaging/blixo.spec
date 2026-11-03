# PyInstaller spec for Blixo. Build with:  pyinstaller packaging/blixo.spec
from pathlib import Path

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root / "src")],
    datas=[(str(root / "src" / "blixo" / "data"), "blixo/data"),
           (str(root / "examples"), "examples")],
    hiddenimports=["matplotlib.backends.backend_qtagg", "matplotlib.backends.backend_pdf",
                   "matplotlib.backends.backend_agg", "PySide6.QtPrintSupport",
                   "scipy.sparse.linalg", "scipy.spatial", "olefile"],
    excludes=["tkinter", "PyQt5", "PyQt6", "IPython", "pytest",
              # Qt modules Blixo does not use (keeps the installer small)
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
              "PySide6.QtWebChannel", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQml",
              "PySide6.QtQuickWidgets", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtMultimedia",
              "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtPdf",
              "PySide6.QtPdfWidgets", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtLocation",
              "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtSql", "PySide6.QtTest",
              "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Blixo",
    icon=str(root / "packaging" / "blixo.ico"),
    console=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Blixo")
