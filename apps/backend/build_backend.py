from pathlib import Path
import shutil
import sys
import os

import PyInstaller.__main__


ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
MODEL_DIRECTORY = Path(
    os.environ.get(
        "YANTU_EMBEDDING_MODEL_DIR",
        str(ROOT / "models" / "fast-bge-small-zh-v1.5"),
    )
).resolve()
TOOLCHAIN_BIN = Path(
    os.environ.get("YANTU_TOOLCHAIN_DIR", str(ROOT / "toolchain" / "bin"))
).resolve()


def main() -> None:
    target = DIST / "yantu-backend"
    model_data = (
        [f"--add-data={MODEL_DIRECTORY};models/fast-bge-small-zh-v1.5"]
        if MODEL_DIRECTORY.is_dir() else []
    )
    if target.exists():
        shutil.rmtree(target)
    PyInstaller.__main__.run(
        [
            str(ROOT / "run_backend.py"),
            "--name=yantu-backend",
            "--noconfirm",
            "--clean",
            "--onedir",
            "--console",
            f"--distpath={DIST}",
            f"--workpath={BUILD}",
            f"--specpath={ROOT}",
            f"--paths={ROOT}",
            f"--add-data={ROOT / 'migrations'};migrations",
            # Alembic resolves this file relative to the bundled backend root
            # during first-start database initialization and demo restoration.
            f"--add-data={ROOT / 'alembic.ini'};.",
            f"--add-data={ROOT / 'app' / 'data'};app/data",
            *model_data,
            "--collect-all=uvicorn",
            "--collect-all=fastembed",
            "--collect-all=onnxruntime",
            "--hidden-import=uvicorn.logging",
            "--hidden-import=uvicorn.loops.auto",
            "--hidden-import=uvicorn.protocols.http.auto",
            "--hidden-import=uvicorn.protocols.websockets.auto",
            "--hidden-import=uvicorn.lifespan.on",
        ]
    )
    executable = target / "yantu-backend.exe"
    if not executable.exists():
        raise FileNotFoundError(f"PyInstaller did not create {executable}")
    runtime = target / "python-runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    python_root = Path(sys.base_prefix)
    for name in ("python.exe", "python3.dll", f"python{sys.version_info.major}{sys.version_info.minor}.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        source = python_root / name
        if source.exists():
            shutil.copy2(source, runtime / name)
    shutil.copytree(
        python_root / "DLLs",
        runtime / "DLLs",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*_test.pyd"),
    )
    shutil.copytree(
        python_root / "Lib",
        runtime / "Lib",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("site-packages", "__pycache__", "*.pyc", "test", "tests", "idlelib", "tkinter", "turtledemo"),
    )
    toolchain = TOOLCHAIN_BIN.parent
    include_toolchain = os.environ.get("YANTU_INCLUDE_TOOLCHAIN", "0").strip().lower() in {"1", "true", "yes"}
    if include_toolchain and toolchain.exists():
        shutil.copytree(toolchain, target / "toolchain", dirs_exist_ok=True)
        print(f"Portable C/C++ toolchain copied: {target / 'toolchain'}")
    else:
        print("Portable C/C++ toolchain not included (system compiler mode)")
    print(f"Backend bundle ready: {executable}")
    print(f"Python runner ready: {runtime / 'python.exe'}")


if __name__ == "__main__":
    main()
