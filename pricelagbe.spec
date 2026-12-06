# PyInstaller recipe for Price Lagbe (Windows and Linux).
#   pyinstaller --noconfirm pricelagbe.spec
# Result: dist/PriceLagbe/  (PriceLagbe.exe on Windows, PriceLagbe on Linux)
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [
    ("app/templates", "app/templates"),
    ("app/static", "app/static"),
    ("app/default_pages.json", "app"),
    ("assets", "assets"),
]
datas += collect_data_files("tzdata")  # time zones (Windows has none built in)

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + [
        "h11",
        "multipart",
        "python_multipart",
        "jinja2.ext",
        "sqlalchemy.dialects.sqlite",
        "PIL.WebPImagePlugin",
        "PIL.PngImagePlugin",
        "PIL.JpegImagePlugin",
        "PIL.GifImagePlugin",
        "lxml.etree",
        "lxml._elementpath",
        "tzdata",
    ]
)

a = Analysis(
    ["pricelagbe.py"],
    pathex=["."],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "playwright", "psycopg2", "alembic", "matplotlib", "numpy", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PriceLagbe",
    console=False,  # no black console window on Windows
    icon="assets/icon.ico" if sys.platform == "win32" else None,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PriceLagbe", upx=False)
