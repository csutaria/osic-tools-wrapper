from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

try:
    import tomllib  # type: ignore
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None

REPO_ROOT = Path(__file__).resolve().parents[2]
OSIC_BIN = REPO_ROOT / "bin" / "osic"
SHIMS_DIR = REPO_ROOT / "src" / "osic_wrapper" / "shims"
SKY130_TEMPLATE = (
    REPO_ROOT / "src" / "osic_wrapper" / "templates" / "designinit_sky130.sh"
)
MAN_PAGE = REPO_ROOT / "share" / "man" / "man1" / "osic.1"
ZSH_COMPLETION = REPO_ROOT / "share" / "zsh" / "site-functions" / "_osic"
BASH_COMPLETION = REPO_ROOT / "share" / "bash-completion" / "completions" / "osic"

DEFAULT_IMAGE = "hpretl/iic-osic-tools:latest"
DEFAULT_STATE_ROOT = (
    Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
    / "osic-wrapper"
)
DEFAULT_CONFIG = (
    Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    / "osic-wrapper"
    / "config.toml"
)
STATE_REGISTRY = "registry.json"
FALLBACK_DIR = "fallbacks"
CONTAINER_MOUNT = "/foss/designs"
STATE_MOUNT = "/osic-wrapper-state"
GUI_ALWAYS = {"klayout", "magic", "xschem", "gtkwave"}
GUI_POSSIBLE = {"ngspice"}
DEFAULT_SHIMS = [
    "make",
    "ngspice",
    "klayout",
    "magic",
    "xschem",
    "netgen",
    "gtkwave",
    "iverilog",
    "yosys",
    "openroad",
    "librelane",
]
POTENTIAL_PDK_MARKERS = {
    "sky130A": "sky130A",
    "sky130": "sky130A",
    "gf180mcuD": "gf180mcuD",
    "gf180": "gf180mcuD",
    "ihp-sg13g2": "ihp-sg13g2",
    "sg13g2": "ihp-sg13g2",
}
HEADLESS_MAKE_TARGETS = {
    "check",
    "clean",
    "distclean",
    "test",
    "lint",
    "fmt",
    "format",
    "help",
    "doctor",
}
COMMAND_ORDER = [
    "doctor",
    "up",
    "down",
    "ps",
    "activate",
    "deactivate",
    "enter",
    "shell",
    "term",
    "help",
    "man",
    "completion",
]
COMMAND_HELP = {
    "doctor": "Inspect project resolution, Docker state, and GUI prerequisites.",
    "up": "Start or reuse the detached project container.",
    "down": "Stop the current project container or all managed containers.",
    "ps": "List managed projects and their container status.",
    "activate": "Print shell code to activate the current shell in-place.",
    "deactivate": "Print shell code that removes the current activation.",
    "enter": "Open a new local zsh with osic shims active for this project.",
    "shell": "Open an interactive shell directly inside the project container.",
    "term": "Open a new macOS Terminal window and enter the activated shell there.",
    "help": "Show top-level or per-command help text.",
    "man": "Open the bundled man page or print its path.",
    "completion": "Print shell completion scripts for bash or zsh.",
}
ROOT_HELP = "Override project root detection for this invocation."
SHARED_ROOT_HELP = "Force multiple directories to reuse a single shared root."
GLOBAL_EPILOG = textwrap.dedent(
    """\
    Examples:
      osic up
      osic enter
      osic help enter
      osic completion zsh
      eval "$(osic activate)"
    """
)
COMMAND_EPILOG = {
    "doctor": "Example:\n  osic doctor",
    "up": "Examples:\n  osic up\n  osic up --shared-root ~/eda/course-work",
    "down": "Examples:\n  osic down\n  osic down --all",
    "ps": "Example:\n  osic ps",
    "activate": 'Example:\n  eval "$(osic activate)"',
    "deactivate": 'Example:\n  eval "$(osic deactivate)"',
    "enter": "Example:\n  osic enter",
    "shell": "Example:\n  osic shell",
    "term": "Example:\n  osic term",
    "help": "Examples:\n  osic help\n  osic help enter",
    "man": "Examples:\n  osic man\n  osic man --path",
    "completion": "Examples:\n  osic completion zsh\n  osic completion bash --path",
}


class OsicError(RuntimeError):
    pass


def shell_quote(value: str) -> str:
    return shlex.quote(value)


def completion_path(shell: str) -> Path:
    if shell == "zsh":
        return ZSH_COMPLETION
    if shell == "bash":
        return BASH_COMPLETION
    raise OsicError(f"Unsupported completion shell: {shell}")


def state_dir() -> Path:
    requested = Path(os.environ.get("OSIC_STATE_DIR", DEFAULT_STATE_ROOT)).expanduser()
    candidates = [requested]

    if requested != DEFAULT_STATE_ROOT:
        candidates.append(DEFAULT_STATE_ROOT)

    tmp_fallback = Path(tempfile.gettempdir()) / f"osic-wrapper-{os.getuid()}"
    if tmp_fallback not in candidates:
        candidates.append(tmp_fallback)

    for root in candidates:
        try:
            root.mkdir(parents=True, exist_ok=True)
            (root / FALLBACK_DIR).mkdir(parents=True, exist_ok=True)
            probe = root / ".write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return root
        except PermissionError:
            continue
        except OSError:
            continue

    raise OsicError("Unable to create the osic-wrapper state directory.")


def config_path() -> Path:
    return Path(os.environ.get("OSIC_CONFIG", DEFAULT_CONFIG)).expanduser()


def load_config() -> dict:
    path = config_path()
    if not path.exists() or tomllib is None:
        return {}
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    if not isinstance(data, dict):
        return {}
    return data


def registry_path() -> Path:
    return state_dir() / STATE_REGISTRY


def load_registry() -> dict:
    path = registry_path()
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise OsicError("State registry is corrupted.")
    return data


def save_registry(registry: dict) -> None:
    path = registry_path()
    with path.open("w", encoding="utf-8") as handle:
        json.dump(registry, handle, indent=2, sort_keys=True)


def canonical_path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def path_contains(parent: Path, child: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def docker_image(config: dict, registry_entry: dict, args: argparse.Namespace) -> str:
    if getattr(args, "image", None):
        return args.image
    if os.environ.get("OSIC_IMAGE"):
        return os.environ["OSIC_IMAGE"]

    tag = getattr(args, "tag", None) or os.environ.get("OSIC_TAG")
    base = registry_entry.get("image") or config.get("image", DEFAULT_IMAGE)

    if tag:
        if ":" in base.split("/")[-1]:
            return f"{base.rsplit(':', 1)[0]}:{tag}"
        return f"{base}:{tag}"

    return base


def docker_is_running() -> bool:
    result = subprocess.run(
        ["docker", "info"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def docker_container_status(container_name: str) -> str:
    result = subprocess.run(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            f"name=^{container_name}$",
            "--format",
            "{{.Status}}",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return "docker-unavailable"
    status = result.stdout.strip()
    return status or "missing"


def docker_container_image(container_name: str) -> str | None:
    result = subprocess.run(
        [
            "docker",
            "inspect",
            "--format",
            "{{.Config.Image}}",
            container_name,
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def run_checked(
    cmd: list[str], *, capture_output: bool = False, text: bool = True
) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=capture_output, text=text, check=True)
    except FileNotFoundError as exc:
        raise OsicError(f"Required executable not found: {cmd[0]}") from exc
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip() if isinstance(exc.stderr, str) else ""
        stdout = exc.stdout.strip() if isinstance(exc.stdout, str) else ""
        details = stderr or stdout
        if details:
            raise OsicError(details) from exc
        raise OsicError(f"Command failed: {' '.join(cmd)}") from exc


def git_toplevel(cwd: Path) -> Path | None:
    result = subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return canonical_path(value) if value else None


def nearest_designinit_ancestor(cwd: Path) -> Path | None:
    current = cwd
    while True:
        if (current / ".designinit").exists():
            return current
        if current.parent == current:
            return None
        current = current.parent


def deepest_managed_root(cwd: Path, registry: dict) -> Path | None:
    matches: list[Path] = []
    for root_text in registry.keys():
        root = Path(root_text)
        if path_contains(root, cwd):
            matches.append(root)
    if not matches:
        return None
    return max(matches, key=lambda item: len(item.parts))


def resolve_root(
    args: argparse.Namespace, cwd: Path, registry: dict
) -> tuple[Path, bool]:
    if getattr(args, "shared_root", None):
        return canonical_path(args.shared_root), True
    if getattr(args, "root", None):
        return canonical_path(args.root), False

    managed = deepest_managed_root(cwd, registry)
    if managed is not None:
        return managed, bool(registry.get(str(managed), {}).get("shared_root"))

    git_root = git_toplevel(cwd)
    if git_root is not None:
        return git_root, False

    design_root = nearest_designinit_ancestor(cwd)
    if design_root is not None:
        return design_root, False

    return cwd, False


def project_hash(root: Path) -> str:
    return hashlib.sha1(str(root).encode("utf-8")).hexdigest()[:12]


def container_name(root: Path) -> str:
    return f"osic-{project_hash(root)}"


def fallback_path(root: Path) -> Path:
    return state_dir() / FALLBACK_DIR / f"{project_hash(root)}.designinit"


def detect_pdk(root: Path) -> str | None:
    max_files = 250
    max_size = 256 * 1024
    inspected = 0
    patterns = sorted(POTENTIAL_PDK_MARKERS.keys(), key=len, reverse=True)
    for path in root.rglob("*"):
        if inspected >= max_files:
            break
        if not path.is_file():
            continue
        if path.name.startswith(".git"):
            continue
        try:
            if path.stat().st_size > max_size:
                continue
        except OSError:
            continue
        inspected += 1
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for marker in patterns:
            if marker in content:
                return POTENTIAL_PDK_MARKERS[marker]
    return None


def designinit_contents(pdk: str) -> str:
    if pdk == "sky130A":
        return SKY130_TEMPLATE.read_text(encoding="utf-8")
    if pdk == "gf180mcuD":
        return textwrap.dedent(
            """\
            export PDK_ROOT=/foss/pdks

            export PDK=gf180mcuD
            export PDKPATH=/foss/pdks/gf180mcuD

            export STD_CELL_LIBRARY=gf180mcu_fd_sc_mcu7t5v0
            export SPICE_USERINIT_DIR=/foss/pdks/gf180mcuD/libs.tech/ngspice
            export KLAYOUT_PATH=/headless/.klayout:/foss/pdks/gf180mcuD/libs.tech/klayout:/foss/pdks/gf180mcuD/libs.tech/klayout/tech
            """
        )
    if pdk == "ihp-sg13g2":
        return textwrap.dedent(
            """\
            export PDK_ROOT=/foss/pdks

            export PDK=ihp-sg13g2
            export PDKPATH=/foss/pdks/ihp-sg13g2

            export STD_CELL_LIBRARY=sg13g2_stdcell
            export SPICE_USERINIT_DIR=/foss/pdks/ihp-sg13g2/libs.tech/ngspice
            export KLAYOUT_PATH=/headless/.klayout:/foss/pdks/ihp-sg13g2/libs.tech/klayout:/foss/pdks/ihp-sg13g2/libs.tech/klayout/tech
            """
        )
    return designinit_contents("sky130A")


def ensure_fallback(root: Path) -> tuple[Path | None, str | None]:
    if (root / ".designinit").exists():
        return None, None

    detected = detect_pdk(root)
    pdk = detected or "sky130A"
    path = fallback_path(root)
    path.write_text(designinit_contents(pdk), encoding="utf-8")
    if detected is None:
        return path, "No .designinit found; generated a fallback sky130A environment."
    return path, None


def container_cwd(root: Path, cwd: Path) -> str:
    if path_contains(root, cwd):
        rel = cwd.relative_to(root)
        if not rel.parts:
            return CONTAINER_MOUNT
        return str(Path(CONTAINER_MOUNT) / rel)
    return CONTAINER_MOUNT


def default_container_user() -> str:
    if sys.platform == "darwin":
        return "1000:1000"
    return f"{os.getuid()}:{os.getgid()}"


def wait_for_docker(timeout: int = 120) -> None:
    start = time.time()
    while time.time() - start < timeout:
        if docker_is_running():
            return
        time.sleep(2)
    raise OsicError("Docker did not become ready in time.")


def ensure_docker_started() -> None:
    if docker_is_running():
        return
    if sys.platform == "darwin":
        try:
            subprocess.run(
                ["open", "-a", "Docker"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError as exc:
            raise OsicError(
                "Docker Desktop is not installed or `open` is unavailable."
            ) from exc
        wait_for_docker()
        return
    raise OsicError("Docker is not running.")


def xhost_path() -> str | None:
    for candidate in ("/opt/X11/bin/xhost", shutil.which("xhost")):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def ensure_xquartz() -> None:
    if sys.platform != "darwin":
        return

    xquartz_app = Path("/Applications/Utilities/XQuartz.app")
    if not xquartz_app.exists():
        raise OsicError("XQuartz is required for GUI tools but is not installed.")

    subprocess.run(
        ["open", "-a", "XQuartz"],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1)

    defaults = subprocess.run(
        ["defaults", "read", "org.xquartz.x11", "enable_iglx"],
        capture_output=True,
        text=True,
        check=False,
    )
    if defaults.returncode == 0 and defaults.stdout.strip() == "0":
        raise OsicError(
            "XQuartz indirect OpenGL is disabled. Enable it and restart XQuartz."
        )

    xhost = xhost_path()
    if xhost:
        subprocess.run(
            [xhost, "+localhost"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def should_use_tty() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def command_needs_gui(tool: str, argv: list[str]) -> bool:
    auto_gui = os.environ.get("OSIC_AUTO_GUI", "1")
    if auto_gui in {"0", "false", "False", "no"}:
        return False

    if tool in GUI_ALWAYS:
        return True
    if tool in GUI_POSSIBLE:
        return "-b" not in argv and "--batch" not in argv
    if tool == "make":
        goals = [arg for arg in argv if not arg.startswith("-") and "=" not in arg]
        if not goals:
            return True
        return not set(goals).issubset(HEADLESS_MAKE_TARGETS)
    return False


def docker_exec_args(
    ctx: dict,
    tool: str,
    argv: list[str],
    *,
    interactive_shell: bool = False,
    force_gui: bool = False,
) -> list[str]:
    need_gui = force_gui or command_needs_gui(tool, argv)
    if need_gui:
        ensure_xquartz()

    cmd = ["docker", "exec"]
    if should_use_tty():
        cmd.extend(["-i", "-t"])
    elif sys.stdin.isatty():
        cmd.append("-i")
    cmd.extend(
        [
            "-e",
            f"OSIC_CWD={ctx['container_cwd']}",
            "-e",
            f"OSIC_FALLBACK={ctx['container_fallback']}",
            ctx["container_name"],
            "bash",
            "-lc",
        ]
    )

    if interactive_shell:
        script = (
            'if [ -n "$OSIC_FALLBACK" ] && [ -f "$OSIC_FALLBACK" ]; then . "$OSIC_FALLBACK"; fi; '
            'cd "$OSIC_CWD" && exec bash -i'
        )
        cmd.append(script)
        return cmd

    script = (
        'if [ -n "$OSIC_FALLBACK" ] && [ -f "$OSIC_FALLBACK" ]; then . "$OSIC_FALLBACK"; fi; '
        'cd "$OSIC_CWD" && exec "$@"'
    )
    cmd.extend([script, "bash", tool, *argv])
    return cmd


def entry_for_root(
    root: Path, shared_root: bool, registry_entry: dict, args: argparse.Namespace
) -> dict:
    image = docker_image(load_config(), registry_entry, args)
    fallback, warning = ensure_fallback(root)
    return {
        "root": str(root),
        "shared_root": shared_root,
        "container_name": container_name(root),
        "image": image,
        "fallback_path": str(fallback) if fallback else "",
        "warning": warning or "",
    }


def ensure_project(args: argparse.Namespace, cwd: Path) -> dict:
    registry = load_registry()
    root, shared_root = resolve_root(args, cwd, registry)
    entry = registry.get(str(root), {})
    merged = entry_for_root(root, shared_root, entry, args)

    # Do not overwrite with registry entry blindly, entry_for_root has the fully resolved state.
    merged["container_cwd"] = container_cwd(root, cwd)
    merged["container_fallback"] = (
        f"{STATE_MOUNT}/{FALLBACK_DIR}/{Path(merged['fallback_path']).name}"
        if merged.get("fallback_path")
        else ""
    )
    return merged


def save_entry(entry: dict) -> None:
    registry = load_registry()
    registry[entry["root"]] = {
        "root": entry["root"],
        "shared_root": entry["shared_root"],
        "container_name": entry["container_name"],
        "image": entry["image"],
        "fallback_path": entry.get("fallback_path", ""),
    }
    save_registry(registry)


def ensure_container(entry: dict) -> None:
    ensure_docker_started()

    name = entry["container_name"]
    status = docker_container_status(name)

    if status != "missing" and status != "docker-unavailable":
        existing_image = docker_container_image(name)
        if existing_image and existing_image != entry["image"]:
            print(
                f"info: recreating container {name} to switch image to {entry['image']}"
            )
            run_checked(["docker", "rm", "-f", name], capture_output=True)
            status = "missing"

    if status.startswith("Up "):
        save_entry(entry)
        return

    if status != "missing" and status != "docker-unavailable":
        run_checked(["docker", "start", name], capture_output=True)
        save_entry(entry)
        return

    user = default_container_user()
    root = entry["root"]
    state_root = str(state_dir())
    cmd = [
        "docker",
        "run",
        "-d",
        "--name",
        name,
        "--user",
        user,
        "--security-opt",
        "seccomp=unconfined",
        "-e",
        "DISPLAY=host.docker.internal:0",
        "-e",
        "LIBGL_ALWAYS_INDIRECT=1",
        "-e",
        "IIC_OSIC_TOOLS_QUIET=1",
        "-v",
        f"{root}:{CONTAINER_MOUNT}:rw",
        "-v",
        f"{state_root}:{STATE_MOUNT}:rw",
        entry["image"],
        "-s",
        "sleep",
        "infinity",
    ]
    run_checked(cmd, capture_output=True)
    save_entry(entry)


def print_doctor(entry: dict) -> int:
    print(f"cwd: {Path.cwd()}")
    print(f"resolved root: {entry['root']}")
    print(f"shared root: {entry['shared_root']}")
    print(f"container: {entry['container_name']}")
    print(f"image: {entry['image']}")
    print(f"docker running: {'yes' if docker_is_running() else 'no'}")
    print(f"container status: {docker_container_status(entry['container_name'])}")
    print(f"fallback designinit: {entry.get('fallback_path') or 'none'}")
    if entry.get("warning"):
        print(f"warning: {entry['warning']}")
    if sys.platform == "darwin":
        print(
            f"xquartz installed: {'yes' if Path('/Applications/Utilities/XQuartz.app').exists() else 'no'}"
        )
        print(f"xhost available: {'yes' if bool(xhost_path()) else 'no'}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    entry = ensure_project(args, Path.cwd())
    return print_doctor(entry)


def cmd_up(args: argparse.Namespace) -> int:
    entry = ensure_project(args, Path.cwd())
    ensure_container(entry)
    print(f"ready: {entry['container_name']}")
    if entry.get("warning"):
        print(f"warning: {entry['warning']}")
    return 0


def stop_container(name: str) -> None:
    status = docker_container_status(name)
    if status.startswith("Up "):
        run_checked(["docker", "stop", name])


def cmd_down(args: argparse.Namespace) -> int:
    registry = load_registry()
    if args.all:
        for entry in registry.values():
            stop_container(entry["container_name"])
        print("stopped all managed containers")
        return 0

    entry = ensure_project(args, Path.cwd())
    stop_container(entry["container_name"])
    print(f"stopped: {entry['container_name']}")
    return 0


def cmd_ps(args: argparse.Namespace) -> int:
    del args
    registry = load_registry()
    if not registry:
        print("no managed projects")
        return 0
    for root_text in sorted(registry.keys()):
        entry = registry[root_text]
        status = docker_container_status(entry["container_name"])
        print(f"{entry['container_name']}\t{status}\t{root_text}")
    return 0


def activation_lines(entry: dict) -> list[str]:
    shim_path = str(SHIMS_DIR)
    shell_lines = [
        "export OSIC_ACTIVE=1",
        f"export OSIC_ROOT={shell_quote(entry['root'])}",
        f"export OSIC_CONTAINER={shell_quote(entry['container_name'])}",
        f"export OSIC_SHARED_ROOT={shell_quote('1' if entry['shared_root'] else '0')}",
        f"export OSIC_STATE_DIR={shell_quote(str(state_dir()))}",
        f"export OSIC_SHIMS_DIR={shell_quote(shim_path)}",
        'if [ -z "${OSIC_ORIGINAL_PATH:-}" ]; then export OSIC_ORIGINAL_PATH="$PATH"; fi',
        'export PATH="$OSIC_SHIMS_DIR:$PATH"',
        "osic() {",
        '  if [ "$1" = "deactivate" ]; then',
        "    shift",
        f'    eval "$(command {shell_quote(str(OSIC_BIN))} __deactivate_env "$@")"',
        "    return",
        "  fi",
        f'  command {shell_quote(str(OSIC_BIN))} "$@"',
        "}",
        "hash -r 2>/dev/null || true",
    ]
    return shell_lines


def cmd_activate(args: argparse.Namespace) -> int:
    entry = ensure_project(args, Path.cwd())
    ensure_container(entry)
    print("\n".join(activation_lines(entry)))
    return 0


def cmd__deactivate_env(args: argparse.Namespace) -> int:
    del args
    lines = [
        'if [ -n "${OSIC_ORIGINAL_PATH:-}" ]; then export PATH="$OSIC_ORIGINAL_PATH"; fi',
        "unset OSIC_ACTIVE OSIC_ROOT OSIC_CONTAINER OSIC_SHARED_ROOT OSIC_STATE_DIR OSIC_ORIGINAL_PATH OSIC_SHIMS_DIR",
        "unset -f osic 2>/dev/null || true",
        "hash -r 2>/dev/null || true",
    ]
    print("\n".join(lines))
    return 0


def cmd_deactivate(args: argparse.Namespace) -> int:
    del args
    return cmd__deactivate_env(argparse.Namespace())


def entered_shell_rc(entry: dict) -> str:
    activation = "\n".join(activation_lines(entry))
    return textwrap.dedent(
        f"""\
        if [ -f "$HOME/.zshrc" ]; then
          source "$HOME/.zshrc"
        fi
        {activation}
        """
    )


def cmd_enter(args: argparse.Namespace) -> int:
    entry = ensure_project(args, Path.cwd())
    ensure_container(entry)

    with tempfile.TemporaryDirectory(prefix="osic-enter-") as tempdir:
        rc_path = Path(tempdir) / ".zshrc"
        rc_path.write_text(entered_shell_rc(entry), encoding="utf-8")
        env = os.environ.copy()
        env["ZDOTDIR"] = tempdir
        return subprocess.run(["zsh", "-i"], env=env, check=False).returncode


def cmd_shell(args: argparse.Namespace) -> int:
    entry = ensure_project(args, Path.cwd())
    ensure_container(entry)
    cmd = docker_exec_args(entry, "bash", [], interactive_shell=True)
    return subprocess.run(cmd, check=False).returncode


def cmd_term(args: argparse.Namespace) -> int:
    entry = ensure_project(args, Path.cwd())
    ensure_container(entry)

    root_arg = f"--root {shell_quote(entry['root'])}"
    if entry["shared_root"]:
        root_arg = f"--shared-root {shell_quote(entry['root'])}"

    command = f"cd {shell_quote(str(Path.cwd()))} && exec {shell_quote(str(OSIC_BIN))} enter {root_arg}"
    osa = textwrap.dedent(
        f"""\
        tell application "Terminal"
          activate
          do script {json.dumps(command)}
        end tell
        """
    )
    return subprocess.run(["osascript", "-e", osa], check=False).returncode


def cmd_help(args: argparse.Namespace) -> int:
    if args.topic is None:
        args._parser.print_help()
        return 0

    target = args._command_parsers.get(args.topic)
    if target is None:
        raise OsicError(f"Unknown help topic: {args.topic}")
    target.print_help()
    return 0


def cmd_man(args: argparse.Namespace) -> int:
    if args.path:
        print(MAN_PAGE)
        return 0

    if shutil.which("man") and sys.stdout.isatty():
        return subprocess.run(["man", str(MAN_PAGE)], check=False).returncode

    print(MAN_PAGE)
    return 0


def cmd_completion(args: argparse.Namespace) -> int:
    path = completion_path(args.shell)
    if args.path:
        print(path)
        return 0

    print(path.read_text(encoding="utf-8"), end="")
    return 0


def cmd_shim(args: argparse.Namespace) -> int:
    if not args.tool:
        raise OsicError("No shim tool name provided.")
    entry = ensure_project(args, Path.cwd())
    ensure_container(entry)
    cmd = docker_exec_args(entry, args.tool, args.argv)
    return subprocess.run(cmd, check=False).returncode


def build_parser(
    include_internal: bool = False,
) -> tuple[argparse.ArgumentParser, dict[str, argparse.ArgumentParser]]:
    parser = argparse.ArgumentParser(
        prog="osic",
        description="Host-native wrapper for IIC-OSIC-TOOLS on macOS.",
        epilog=GLOBAL_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="command")
    command_parsers: dict[str, argparse.ArgumentParser] = {}

    def add_command(
        name: str,
        *,
        help_text: str | None = None,
        description: str | None = None,
        epilog: str | None = None,
        hidden: bool = False,
    ) -> argparse.ArgumentParser:
        cmd_parser = subparsers.add_parser(
            name,
            help=(
                argparse.SUPPRESS
                if hidden
                else (help_text or COMMAND_HELP.get(name, ""))
            ),
            description=description or COMMAND_HELP.get(name, ""),
            epilog=epilog or COMMAND_EPILOG.get(name),
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        command_parsers[name] = cmd_parser
        return cmd_parser

    def add_root_options(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("--root", help=ROOT_HELP)
        subparser.add_argument("--shared-root", help=SHARED_ROOT_HELP)
        subparser.add_argument(
            "--image",
            help="Override the container image to use (e.g., hpretl/iic-osic-tools:2025.07). Can also be set via OSIC_IMAGE environment variable.",
        )
        subparser.add_argument(
            "--tag",
            help="Override just the image tag to use (e.g., 2025.07). Can also be set via OSIC_TAG environment variable.",
        )

    doctor = add_command("doctor")
    add_root_options(doctor)
    doctor.set_defaults(func=cmd_doctor)

    up = add_command("up")
    add_root_options(up)
    up.set_defaults(func=cmd_up)

    down = add_command("down")
    add_root_options(down)
    down.add_argument(
        "--all", action="store_true", help="Stop every managed project container."
    )
    down.set_defaults(func=cmd_down)

    ps = add_command("ps")
    ps.set_defaults(func=cmd_ps)

    activate = add_command("activate")
    add_root_options(activate)
    activate.set_defaults(func=cmd_activate)

    deactivate = add_command("deactivate")
    deactivate.set_defaults(func=cmd_deactivate)

    enter = add_command("enter")
    add_root_options(enter)
    enter.set_defaults(func=cmd_enter)

    shell = add_command("shell")
    add_root_options(shell)
    shell.set_defaults(func=cmd_shell)

    term = add_command("term")
    add_root_options(term)
    term.set_defaults(func=cmd_term)

    help_cmd = add_command("help")
    help_cmd.add_argument(
        "topic", nargs="?", choices=COMMAND_ORDER, help="Command to describe."
    )
    help_cmd.set_defaults(func=cmd_help)

    man_cmd = add_command("man")
    man_cmd.add_argument(
        "--path",
        action="store_true",
        help="Print the bundled man page path instead of opening it.",
    )
    man_cmd.set_defaults(func=cmd_man)

    completion = add_command("completion")
    completion.add_argument(
        "shell", choices=("bash", "zsh"), help="Shell completion format to print."
    )
    completion.add_argument(
        "--path",
        action="store_true",
        help="Print the completion file path instead of its contents.",
    )
    completion.set_defaults(func=cmd_completion)

    if include_internal:
        internal_deactivate = add_command("__deactivate_env", hidden=True)
        internal_deactivate.set_defaults(func=cmd__deactivate_env)

        shim = add_command("__shim", hidden=True)
        add_root_options(shim)
        shim.add_argument("tool")
        shim.add_argument("argv", nargs=argparse.REMAINDER)
        shim.set_defaults(func=cmd_shim)

    return parser, command_parsers


def main() -> int:
    argv = sys.argv[1:]
    include_internal = bool(argv) and argv[0].startswith("__")
    parser, command_parsers = build_parser(include_internal=include_internal)
    args = parser.parse_args(argv)
    args._parser = parser
    args._command_parsers = command_parsers
    try:
        return args.func(args)
    except OsicError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
