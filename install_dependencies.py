import importlib
import subprocess
import sys

PACKAGES = [
    ("matplotlib", "matplotlib"),
    ("pypdf", "pypdf"),
    ("reportlab", "reportlab"),
    ("cadquery", "cadquery"),
]


def ensure_pip() -> bool:
    """Verify pip is available, or attempt to bootstrap it via ensurepip."""
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("pip was not found; attempting to install it via ensurepip...")
        try:
            subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"], check=True)
            return True
        except Exception as exc:
            print(f"Error: Unable to set up pip ({exc}).")
            return False


def install_package(pip_name: str) -> bool:
    """Install a single package using the active Python interpreter."""
    print(f"\n--- Installing: {pip_name} ---")
    result = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", pip_name])
    return result.returncode == 0


def check_tkinter() -> bool:
    """Check whether the built-in tkinter GUI module is available."""
    try:
        import tkinter  # noqa: F401
        return True
    except ImportError:
        return False


def main() -> int:
    print(f"Python interpreter: {sys.executable}")

    if sys.version_info < (3, 9):
        print("Warning: Python 3.9 or newer is recommended.")

    if not ensure_pip():
        return 1

    print("\nUpgrading pip...")
    subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"])

    failed = []
    for pip_name, _ in PACKAGES:
        if not install_package(pip_name):
            failed.append(pip_name)

    print("\n=== Verifying installed packages ===")
    for pip_name, import_name in PACKAGES:
        try:
            importlib.import_module(import_name)
            print(f"[OK] {pip_name}")
        except ImportError as exc:
            print(f"[ERROR] {pip_name}: {exc}")
            if pip_name not in failed:
                failed.append(pip_name)

    if check_tkinter():
        print("[OK] tkinter (GUI)")
    else:
        print("[ERROR] tkinter is not available in this Python installation.")
        print("        On Debian/Ubuntu Linux, install it with: sudo apt install python3-tk")
        failed.append("tkinter")

    if failed:
        print(f"\nSetup completed with issues. Failed items: {', '.join(failed)}")
        return 1

    print("\nAll dependencies are ready. You can now run Pallets.pyw.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())