import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

MAX_SOURCE_BYTES = 1024 * 1024
MAX_OUTPUT_BYTES = 1024 * 1024
ALLOWED_LANGUAGES = {"python", "c", "cpp"}


class _RetryingTemporaryDirectory(tempfile.TemporaryDirectory):
    def cleanup(self) -> None:
        if self.name and Path(self.name).exists():
            for attempt in range(10):
                try:
                    super().cleanup()
                    return
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.1 * (attempt + 1))
        else:
            super().cleanup()


def _toolchain_directories() -> list[Path]:
    configured = os.environ.get("YANTU_TOOLCHAIN_DIR")
    candidates = [
        Path(configured) if configured else None,
        Path(sys.executable).resolve().parent / "toolchain" / "bin",
        Path(__file__).resolve().parents[2] / "toolchain" / "bin",
        Path.cwd() / "toolchain" / "bin",
    ]
    result: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        if not path or not path.is_dir():
            continue
        resolved = path.resolve()
        key = str(resolved).casefold()
        if key not in seen:
            result.append(resolved)
            seen.add(key)
    return result


def _subprocess_environment(tool_path: str | None = None) -> dict[str, str]:
    # User programs must never inherit backend credentials or application
    # configuration. Keep only the variables required to launch local tools.
    allowed = {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "LANG", "PATH"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    directories = [Path(tool_path).resolve().parent] if tool_path else []
    directories.extend(_toolchain_directories())
    current = [Path(value) for value in env.get("PATH", "").split(os.pathsep) if value]
    ordered: list[str] = []
    seen: set[str] = set()
    for directory in [*directories, *current]:
        value = str(directory)
        key = value.casefold()
        if key not in seen:
            ordered.append(value)
            seen.add(key)
    env["PATH"] = os.pathsep.join(ordered)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _terminate_process_tree(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt" and process.pid:
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            timeout=3,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        process.kill()


def _find_tool(*names: str) -> tuple[str | None, str]:
    for directory in _toolchain_directories():
        for name in names:
            candidate = directory / name
            if candidate.is_file():
                return str(candidate), "bundled"
    for name in names:
        path = shutil.which(name)
        if path:
            return path, "system"
    return None, "missing"


def _tool_version(path: str | None) -> str | None:
    if not path:
        return None
    try:
        completed = subprocess.run(
            [path, "--version"],
            capture_output=True,
            env=_subprocess_environment(path),
            timeout=2,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            check=False,
        )
        output = (completed.stdout or completed.stderr).decode("utf-8", errors="replace").splitlines()
        return output[0].strip()[:160] if output else None
    except (OSError, subprocess.SubprocessError):
        return None


def _compiler_probe(path: str | None, language: str) -> tuple[bool, str | None]:
    if not path:
        return False, "compiler_not_found"
    suffix = ".c" if language == "c" else ".cpp"
    source = '#include <stdio.h>\nint main(void){puts("ok");return 0;}\n' if language == "c" else '#include <iostream>\nint main(){std::cout << "ok"; return 0;}\n'
    with tempfile.TemporaryDirectory(prefix="yantu-compiler-probe-") as directory:
        root = Path(directory)
        source_path = root / f"probe{suffix}"
        executable = root / ("probe.exe" if os.name == "nt" else "probe")
        source_path.write_text(source, encoding="utf-8")
        standard = "-std=c11" if language == "c" else "-std=c++17"
        try:
            result = subprocess.run(
                [path, str(source_path), standard, "-o", str(executable)],
                cwd=root,
                capture_output=True,
                env=_subprocess_environment(path),
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            return False, type(error).__name__
        if result.returncode == 0:
            return True, None
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace").strip().splitlines()
        return False, output[-1][:200] if output else f"exit_{result.returncode}"


def _python_runner() -> str | None:
    configured = os.environ.get("YANTU_PYTHON_RUNNER")
    if configured and Path(configured).is_file():
        return configured
    if not getattr(sys, "frozen", False) and Path(sys.executable).is_file():
        return sys.executable
    return None


@dataclass
class RunResult:
    status: str
    stdout: str
    stderr: str
    exit_code: int | None
    duration_ms: int
    timed_out: bool
    output_truncated: bool
    compile_output: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _truncate(data: bytes) -> tuple[str, bool]:
    truncated = len(data) > MAX_OUTPUT_BYTES
    text = data[:MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n"), truncated


def detect_environment() -> dict[str, object]:
    python = _python_runner()
    gcc, gcc_source = _find_tool("gcc.exe", "gcc")
    gxx, gxx_source = _find_tool("g++.exe", "g++")
    c_version = _tool_version(gcc)
    cpp_version = _tool_version(gxx)
    c_working, c_probe_error = _compiler_probe(gcc, "c")
    cpp_working, cpp_probe_error = _compiler_probe(gxx, "cpp")
    return {
        "python": {"available": bool(python), "path": python, "version": sys.version.split()[0] if python else None},
        "c": {"available": c_working, "path": gcc, "source": gcc_source, "version": c_version, "probe_error": c_probe_error},
        "cpp": {"available": cpp_working, "path": gxx, "source": gxx_source, "version": cpp_version, "probe_error": cpp_probe_error},
        "toolchain": {"bundled_directories": [str(path) for path in _toolchain_directories()]},
        "limits": {"timeout_seconds": 5, "max_output_bytes": MAX_OUTPUT_BYTES,
                   "max_source_bytes": MAX_SOURCE_BYTES, "languages": sorted(ALLOWED_LANGUAGES)},
        "compiler_installation": {
            "required_for": ["c", "cpp"],
            "status": "ready" if c_working and cpp_working else "action_required",
            "summary": "已检测到可工作的本机 C/C++ 编译器" if c_working and cpp_working else "C/C++ 编译器缺失或无法完成链接",
            "recommended": {
                "name": "MSYS2 UCRT64 MinGW-w64",
                "url": "https://www.msys2.org/",
                "command": "pacman -S --needed base-devel mingw-w64-ucrt-x86_64-toolchain",
            },
            "alternatives": [
                {"name": "LLVM/Clang for Windows", "url": "https://github.com/llvm/llvm-project/releases"},
                {"name": "WinLibs MinGW-w64", "url": "https://github.com/brechtsanders/winlibs_mingw/releases"},
            ],
            "detected_sources": {"c": gcc_source, "cpp": gxx_source},
        },
        "security_notice": "本地受限执行不等于高安全级沙箱，请勿运行不可信代码。",
    }


def run_code(language: str, source: str, stdin: str = "", timeout_seconds: float = 5) -> RunResult:
    if language not in ALLOWED_LANGUAGES:
        raise ValueError(f"语言不在白名单中：{language}")
    source_bytes = source.encode("utf-8")
    if len(source_bytes) > MAX_SOURCE_BYTES:
        raise ValueError("源文件超过 1MB 限制")
    timeout_seconds = max(0.1, min(float(timeout_seconds), 10.0))
    started = time.perf_counter()
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with _RetryingTemporaryDirectory(prefix="yantu-code-") as directory:
        root = Path(directory)
        compile_output = ""
        runtime_environment: dict[str, str] | None = None
        if language == "python":
            source_path = root / "main.py"; source_path.write_bytes(source_bytes)
            python = _python_runner()
            if not python:
                return RunResult(
                    status="environment_missing", stdout="", stderr="未检测到随应用提供的 Python Runner。",
                    exit_code=None, duration_ms=round((time.perf_counter()-started)*1000), timed_out=False,
                    output_truncated=False,
                )
            command = [python, "-I", str(source_path)]
            runtime_environment = _subprocess_environment(python)
        else:
            compiler, compiler_source = _find_tool(
                *("gcc.exe", "gcc") if language == "c" else ("g++.exe", "g++")
            )
            if not compiler:
                return RunResult(
                    status="environment_missing", stdout="", stderr=f"未检测到 {'GCC' if language == 'c' else 'G++'}，请在设置中配置编译器路径。",
                    exit_code=None, duration_ms=round((time.perf_counter()-started)*1000), timed_out=False,
                    output_truncated=False,
                )
            source_path = root / ("main.c" if language == "c" else "main.cpp"); source_path.write_bytes(source_bytes)
            executable = root / ("program.exe" if os.name == "nt" else "program")
            compile_command = [compiler, str(source_path), "-O2", "-std=c11" if language == "c" else "-std=c++17", "-o", str(executable)]
            runtime_environment = _subprocess_environment(compiler)
            compiled = subprocess.run(compile_command, cwd=root, capture_output=True, timeout=10, creationflags=creationflags, env=runtime_environment, check=False)
            compile_stdout, out_truncated = _truncate(compiled.stdout + compiled.stderr); compile_output = compile_stdout
            if compiled.returncode != 0:
                return RunResult(status="compile_error", stdout="", stderr=compile_stdout, exit_code=compiled.returncode,
                                 duration_ms=round((time.perf_counter()-started)*1000), timed_out=False,output_truncated=out_truncated,compile_output=compile_output)
            command = [str(executable)]
        try:
            process = subprocess.Popen(
                command,
                cwd=root,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
                env=runtime_environment,
            )
            stdout_bytes, stderr_bytes = process.communicate(input=stdin.encode("utf-8"), timeout=timeout_seconds)
            completed_returncode = process.returncode
            stdout, stdout_truncated = _truncate(stdout_bytes);stderr, stderr_truncated = _truncate(stderr_bytes)
            return RunResult(status="success" if completed_returncode==0 else "runtime_error",stdout=stdout,stderr=stderr,
                             exit_code=completed_returncode,duration_ms=round((time.perf_counter()-started)*1000),timed_out=False,
                             output_truncated=stdout_truncated or stderr_truncated,compile_output=compile_output)
        except subprocess.TimeoutExpired as error:
            _terminate_process_tree(process)
            stdout_bytes, stderr_bytes = process.communicate()
            stdout, out_truncated = _truncate(stdout_bytes or error.stdout or b"");stderr, err_truncated = _truncate(stderr_bytes or error.stderr or b"")
            return RunResult(status="timeout",stdout=stdout,stderr=stderr or f"运行超过 {timeout_seconds:g} 秒，进程已终止。",
                             exit_code=None,duration_ms=round((time.perf_counter()-started)*1000),timed_out=True,
                             output_truncated=out_truncated or err_truncated,compile_output=compile_output)
