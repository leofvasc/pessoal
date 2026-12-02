"""Monta a pasta do OCR Local para Windows (Python embutido + bibliotecas + idioma + código).

Uso: python3 montar.py <pasta_downloads> <pasta_saida>

A pasta de downloads deve conter:
  python.3.12.10.nupkg        Python 3.12.10 oficial para Windows 64 bits (pacote NuGet "python", publicado
                              pela Python Software Foundation: api.nuget.org/v3-flatcontainer/python/3.12.10/)
  whl/                        rodas win_amd64 para Python 3.12:
                                pymupdf-1.26.7-cp310-abi3-win_amd64.whl
                                tesserocr-2.13.0-cp312-cp312-win_amd64.whl (traz o Tesseract 5.5 e o Leptonica)
  tessdata/                   arquivos de idioma (repositórios tesseract-ocr/tessdata_best e tessdata_fast,
                              licença Apache-2.0):
                                por.traineddata       (tessdata_best/por.traineddata)  -> modelo "preciso"
                                por_fast.traineddata  (tessdata_fast/por.traineddata)  -> modelo "rápido"
                                osd.traineddata       (tessdata_best/osd.traineddata)  -> orientação da folha
                                LICENSE

O Python vem do pacote NuGet (o mesmo instalador oficial, em forma de pasta) e é reduzido à forma
"embutida": executáveis e DLLs na raiz, biblioteca padrão compactada em python312.zip.
"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

# partes da biblioteca padrão que o programa não usa
FORA_DA_STDLIB = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "venv", "pydoc_data",
                  "site-packages", "__pycache__", "unittest", "sqlite3", "curses", "dbm", "xmlrpc", "wsgiref"}


def python_embutido(nupkg: Path, destino: Path) -> None:
    tmp = destino.parent / "_nupkg"
    if tmp.exists():
        shutil.rmtree(tmp)
    with zipfile.ZipFile(nupkg) as z:
        z.extractall(tmp)
    ferramentas = tmp / "tools"
    destino.mkdir(parents=True)
    for nome in ("python.exe", "pythonw.exe", "python312.dll", "python3.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(ferramentas / nome, destino / nome)
    for f in (ferramentas / "DLLs").iterdir():
        if f.suffix in (".pyd", ".dll") and f.name not in ("_tkinter.pyd", "tcl86t.dll", "tk86t.dll",
                                                             "_sqlite3.pyd", "sqlite3.dll", "_msi.pyd"):
            shutil.copy2(f, destino / f.name)
    lib = ferramentas / "Lib"
    with zipfile.ZipFile(destino / "python312.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(lib.rglob("*")):
            rel = f.relative_to(lib)
            if f.is_dir() or rel.parts[0] in FORA_DA_STDLIB or "__pycache__" in rel.parts:
                continue
            if f.suffix not in (".py",):
                continue
            z.write(f, rel.as_posix())
    # ._pth: modo isolado; a pasta "src" do programa entra no caminho de importação
    (destino / "python312._pth").write_text("python312.zip\n.\nLib\\site-packages\n..\\src\nimport site\n",
                                            encoding="ascii")
    shutil.rmtree(tmp)


def main(dl: Path, saida: Path) -> None:
    app = saida / "OCR Local"
    if app.exists():
        shutil.rmtree(app)
    py = app / "python"
    python_embutido(dl / "python.3.12.10.nupkg", py)
    site = py / "Lib" / "site-packages"
    site.mkdir(parents=True)
    rodas = sorted(str(p) for p in (dl / "whl").glob("*.whl"))
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--no-compile",
                           "--target", str(site), "--platform", "win_amd64", "--python-version", "3.12",
                           "--implementation", "cp", "--only-binary=:all:", *rodas])
    # limpeza: arquivos de desenvolvimento que não são usados em execução
    shutil.rmtree(site / "pymupdf" / "mupdf-devel", ignore_errors=True)
    shutil.rmtree(site / "bin", ignore_errors=True)
    for sufixo in ("*.pyi", "*.lib", "*.h", "*.c", "*.cpp"):
        for p in list(site.rglob(sufixo)):
            if p.is_file():
                p.unlink()
    for p in list(site.rglob("__pycache__")):
        shutil.rmtree(p, ignore_errors=True)

    # idioma do OCR
    tess = app / "tessdata"
    tess.mkdir()
    for nome in ("por.traineddata", "por_fast.traineddata", "osd.traineddata", "LICENSE"):
        shutil.copy2(dl / "tessdata" / nome, tess / nome)

    # código do programa
    shutil.copytree(RAIZ / "src" / "ocrlocal", app / "src" / "ocrlocal",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for nome in ("LICENCA.txt", "AVISOS.txt", "LEIA-ME.txt"):
        shutil.copy2(RAIZ / nome, app / nome)
    shutil.copy2(RAIZ / "src" / "ocrlocal" / "recursos" / "icone.ico", app / "icone.ico")
    (app / "Abrir OCR Local.vbs").write_text(
        'Set s = CreateObject("WScript.Shell")\r\n'
        'p = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)\r\n'
        's.CurrentDirectory = p\r\n'
        's.Run """" & p & "\\python\\pythonw.exe"" -m ocrlocal", 0, False\r\n', encoding="ascii")
    tamanho = sum(f.stat().st_size for f in app.rglob("*") if f.is_file())
    print(f"Pasta montada: {app} ({tamanho / 1e6:.0f} MB)")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
