"""Локальный запуск на синтетике. SPEC-005."""

import argparse
import base64
import binascii
import getpass
import hashlib
import os
import shutil
import socket
import ssl
import subprocess
import sys
import warnings
from pathlib import Path

LOCAL = Path(".local")
WEB = Path("apps/web")
TEMPLATE = """GIGACHAT_CREDENTIALS=
WEB_TOKEN=
GIGACHAT_SCOPE=GIGACHAT_API_B2B
GIGACHAT_MODEL=GigaChat
GIGACHAT_CA=
"""
FIELDS = {line.split("=")[0] for line in TEMPLATE.splitlines()}


def local(name):
    path = LOCAL / name
    if (
        LOCAL.resolve() != Path.cwd() / LOCAL
        or path.resolve().parent != LOCAL.resolve()
        or path.is_symlink()
    ):
        raise SystemExit("Нужен обычный файл в .local внутри проекта.")
    return path


def configure():
    path = local("gigachat.env")
    if not path.exists():
        with path.open("x", encoding="utf-8") as file:
            path.chmod(0o600)
            file.write(TEMPLATE)
    print("Откройте .local/gigachat.env в редакторе. Заполните GIGACHAT_CREDENTIALS и WEB_TOKEN.")


def hidden(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt).strip()
        except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
            raise SystemExit(
                "Ввод отменён. Для скрытого ввода откройте терминал PowerShell."
            ) from None


def credential(raw):
    key = raw.strip().strip("\"'")
    for prefix in ("key:", "basic "):
        if key.lower().startswith(prefix):
            key = key[len(prefix) :].strip().strip("\"'")
    try:
        if key and base64.b64decode(key, validate=True):
            return key
    except (ValueError, binascii.Error):
        # Некоторые редакторы обрезают завершающие знаки "=" при копировании.
        padded = key + "=" * (-len(key) % 4)
        try:
            identifier, separator, secret = base64.b64decode(padded, validate=True).partition(b":")
            if identifier and separator and secret:
                return padded
        except (ValueError, binascii.Error):
            pass
    return ""


def configuration(fresh):
    path = local("gigachat.env")
    values = {}
    if path.is_file() and not fresh:
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except UnicodeError:
            raise SystemExit("Сохраните .local/gigachat.env в UTF-8.") from None
        for n, line in enumerate(lines, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or key not in FIELDS or key in values:
                raise SystemExit(f"Проверьте строку {n} в .local/gigachat.env.")
            values[key] = value.strip()
    else:
        values = {key: os.getenv(key, "").strip() for key in FIELDS}

    return values


def settings(interactive=False, fresh=False):
    values = configuration(fresh)
    key = "" if fresh else credential(values.get("GIGACHAT_CREDENTIALS", ""))
    if interactive:
        while True:
            hint = " (Enter — использовать настроенный)" if key else ""
            raw = hidden(f"Вставьте ключ авторизации GigaChat{hint}, ввод скрыт: ")
            if not raw and key:
                break
            if token := credential(raw):
                key = token
                break
            print(
                "Нужен полный ключ авторизации из проекта GigaChat, включая знаки = в конце, если они есть. Ctrl+C — выход."
            )
    if not key:
        raise SystemExit("Задайте GIGACHAT_CREDENTIALS или запустите gigachat в терминале.")
    values["GIGACHAT_CREDENTIALS"] = key
    values["GIGACHAT_SCOPE"] = values.get("GIGACHAT_SCOPE") or "GIGACHAT_API_B2B"
    if values["GIGACHAT_SCOPE"] not in {
        "GIGACHAT_API_B2B",
        "GIGACHAT_API_PERS",
        "GIGACHAT_API_CORP",
    }:
        raise SystemExit("Проверьте GIGACHAT_SCOPE.")
    values["GIGACHAT_MODEL"] = values.get("GIGACHAT_MODEL") or "GigaChat"
    validate_ca(values.get("GIGACHAT_CA"))
    return values


def validate_ca(ca):
    if ca:
        try:
            if not Path(ca).resolve().is_relative_to(LOCAL.resolve()):
                raise SystemExit("Положите сертификат в .local и укажите путь .local/root.pem.")
            ssl.create_default_context().load_verify_locations(ca)
        except (OSError, ValueError):
            raise SystemExit("Проверьте файл GIGACHAT_CA в формате PEM.") from None


def web_password(values, interactive=False):
    token = values.get("WEB_TOKEN", "")
    while (
        not token
        or not token.isascii()
        or not token.isprintable()
        or token == values["GIGACHAT_CREDENTIALS"]
    ):
        if not interactive:
            raise SystemExit("Задайте отдельный WEB_TOKEN из латинских символов и цифр.")
        token = hidden(
            "Придумайте отдельный пароль для входа в Web (латиница и цифры), ввод скрыт: "
        )
        values["WEB_TOKEN"] = token


def prepare_web(test):
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not node or not npm:
        raise SystemExit("Установите Node.js LTS с npm и перезапустите терминал.")
    version = subprocess.check_output([node, "-p", "process.versions.node"], text=True).strip()
    if tuple(map(int, version.split(".")[:2])) < (22, 12):
        raise SystemExit("Обновите Node.js до 22.12+ или 24 LTS.")
    digest = hashlib.sha256(version.encode())
    for name in ("package.json", "package-lock.json"):
        digest.update((WEB / name).read_bytes())
    stamp = local("npm.hash")
    if (
        not (WEB / "node_modules/.bin/vite").exists()
        or not stamp.exists()
        or stamp.read_text() != digest.hexdigest()
    ):
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=WEB, check=True)
        stamp.write_text(digest.hexdigest())
    if test:
        subprocess.run([npm, "test"], cwd=WEB, check=True)
        return
    for source in sorted(WEB.iterdir()):
        if source.is_file():
            digest.update(source.name.encode())
            digest.update(source.read_bytes())
    stamp = local("web.hash")
    if (
        not (WEB / "dist/index.html").exists()
        or not stamp.exists()
        or stamp.read_text() != digest.hexdigest()
    ):
        subprocess.run([npm, "run", "build"], cwd=WEB, check=True)
        stamp.write_text(digest.hexdigest())


def seed():
    from alembic import command
    from alembic.config import Config

    from modules.data import store
    from modules.data.catalog import parse_catalog
    from tools.catalog import sample

    command.upgrade(Config("alembic.ini"), "head")
    try:
        store.catalog()
    except store.Missing:
        store.publish(*parse_catalog(sample()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        nargs="?",
        default="demo",
        choices=["doctor", "demo", "config", "check", "gigachat", "test", "live"],
    )
    parser.add_argument(
        "--prompt", action="store_true", help="Ввести ключ и пароль заново без файла настроек"
    )
    parser.add_argument("--port", type=int, default=8000, help="Локальный порт сервера")
    args = parser.parse_args()
    mode = args.mode
    if mode == "doctor":
        from modules.ai import provider

        ca = configuration(args.prompt).get("GIGACHAT_CA")
        validate_ca(ca)
        print(
            "Проверка HTTPS без ключа. Ответ HTTP любого статуса подтверждает связь, доступ к модели не проверяется."
        )
        raise SystemExit(0 if provider.diagnose(ca) else 1)
    if args.prompt and mode != "gigachat":
        parser.error("--prompt доступен в режимах gigachat и doctor")
    if mode in ("demo", "gigachat"):
        if not 1 <= args.port <= 65535:
            parser.error("Укажите порт от 1 до 65535.")
        try:
            with socket.socket() as sock:
                if os.name != "nt":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", args.port))
        except OSError:
            raise SystemExit(
                f"Порт {args.port} недоступен. Остановите прежний сервер (Ctrl+C) или добавьте --port {args.port + 1 if args.port < 65535 else 8001}."
            ) from None
    if Path.cwd() != Path(__file__).resolve().parents[1]:
        raise SystemExit("Запустите команду из корня проекта.")
    db = local("ambitica.sqlite")
    if mode != "check":
        LOCAL.mkdir(mode=0o700, exist_ok=True)
    if mode == "config":
        configure()
        return
    interactive = mode == "gigachat" and sys.stdin.isatty()
    if args.prompt and not interactive:
        raise SystemExit("Для --prompt откройте интерактивный терминал.")
    values = settings(interactive, args.prompt) if mode in ("check", "gigachat", "live") else {}
    if args.prompt:
        values.pop("WEB_TOKEN", None)
    if mode in ("check", "gigachat"):
        web_password(values, interactive)
    if mode == "check":
        print("Формат настроек корректен. Доступ к API не проверялся.")
        return
    for name in FIELDS | {"BOT_API_SECRET", "TELEGRAM_TOKEN", "ESTIMATE_TEMPLATE"}:
        os.environ.pop(name, None)
    os.environ.update(
        DATABASE_URL=f"sqlite:///{db.as_posix()}", AMBITICA_MODE="demo", AMBITICA_AI="local"
    )
    if mode == "test":
        os.environ["DATABASE_URL"] = "sqlite://"
        subprocess.run([sys.executable, "-m", "pytest", "-q"], check=True)
        subprocess.run([sys.executable, "-m", "tools.evaluate"], check=True)
        prepare_web(test=True)
        return
    if mode == "live":
        from modules.ai.provider import ProviderError
        from tools.evaluate import evaluate

        os.environ.update(values)
        try:
            raise SystemExit(0 if evaluate(live=True) else 1)
        except ProviderError as exc:
            raise SystemExit(str(exc)) from None

    prepare_web(test=False)
    seed()
    if mode == "gigachat":
        os.environ.update(values, AMBITICA_MODE="pilot", AMBITICA_AI="gigachat")
        print("GigaChat включён. Для входа используйте WEB_TOKEN. Запросы расходуют пакет.")
    else:
        print("Локальное демо без пароля и без вызовов GigaChat.")
    import uvicorn

    print(f"Откройте http://127.0.0.1:{args.port} в браузере. Остановка — Ctrl+C.")
    uvicorn.run("apps.api.main:app", host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
