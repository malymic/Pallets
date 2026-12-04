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
    """Ověří, zda je k dispozici pip, případně se ho pokusí doplnit přes ensurepip."""
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("pip nebyl nalezen, zkouším ho nainstalovat přes ensurepip...")
        try:
            subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"], check=True)
            return True
        except Exception as exc:
            print(f"Chyba: Nepodařilo se zprovoznit pip ({exc}).")
            return False


def install_package(pip_name: str) -> bool:
    """Nainstaluje jeden balíček pomocí aktuálního interpretu Pythonu."""
    print(f"\n--- Instaluji: {pip_name} ---")
    result = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", pip_name])
    return result.returncode == 0


def check_tkinter() -> bool:
    """Ověří dostupnost vestavěného GUI modulu tkinter."""
    try:
        import tkinter  # noqa: F401
        return True
    except ImportError:
        return False


def main() -> int:
    print(f"Použitý Python: {sys.executable}")

    if sys.version_info < (3, 9):
        print("Upozornění: Doporučená verze Pythonu je 3.9 nebo novější.")

    if not ensure_pip():
        return 1

    print("\nAktualizuji pip...")
    subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"])

    failed = []
    for pip_name, _ in PACKAGES:
        if not install_package(pip_name):
            failed.append(pip_name)

    print("\n=== Kontrola nainstalovaných knihoven ===")
    for pip_name, import_name in PACKAGES:
        try:
            importlib.import_module(import_name)
            print(f"[OK] {pip_name}")
        except ImportError as exc:
            print(f"[CHYBA] {pip_name}: {exc}")
            if pip_name not in failed:
                failed.append(pip_name)

    if check_tkinter():
        print("[OK] tkinter (GUI)")
    else:
        print("[CHYBA] tkinter není v této instalaci Pythonu dostupný.")
        print("        Na Linuxu ho doinstalujte např. příkazem: sudo apt install python3-tk")
        failed.append("tkinter")

    if failed:
        print(f"\nInstalace nebyla zcela dokončena. Problémové položky: {', '.join(failed)}")
        return 1

    print("\nVšechny závislosti jsou připravené. Nyní můžete spustit hlavní skript.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())