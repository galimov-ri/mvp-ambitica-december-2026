"""Локальный запуск на синтетике. SPEC-005."""

import argparse
import base64
import binascii
import hashlib
import os
import shutil
import ssl
import subprocess
import sys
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


def settings():
    path = local("gigachat.env")
    values = {}
    if path.is_file():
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

    key = values.get("GIGACHAT_CREDENTIALS", "").removeprefix("Key:").strip()
    try:
        if not key or not base64.b64decode(key, validate=True):
            raise ValueError
    except (ValueError, binascii.Error):
        raise SystemExit(
            "Задайте полный GIGACHAT_CREDENTIALS без кавычек. См. tools.local config."
        ) from None
    values["GIGACHAT_CREDENTIALS"] = key
    values["GIGACHAT_SCOPE"] = values.get("GIGACHAT_SCOPE") or "GIGACHAT_API_B2B"
    if values["GIGACHAT_SCOPE"] not in {
        "GIGACHAT_API_B2B",
        "GIGACHAT_API_PERS",
        "GIGACHAT_API_CORP",
    }:
        raise SystemExit("Проверьте GIGACHAT_SCOPE.")
    values["GIGACHAT_MODEL"] = values.get("GIGACHAT_MODEL") or "GigaChat"
    if ca := values.get("GIGACHAT_CA"):
        try:
            if not Path(ca).resolve().is_relative_to(LOCAL.resolve()):
                raise SystemExit("Положите сертификат в .local и укажите путь .local/root.pem.")
            ssl.create_default_context().load_verify_locations(ca)
        except (OSError, ValueError):
            raise SystemExit("Проверьте файл GIGACHAT_CA в формате PEM.") from None
    return values


def web_password(values):
    token = values.get("WEB_TOKEN", "")
    if (
        not token
        or not token.isascii()
        or not token.isprintable()
        or token == values["GIGACHAT_CREDENTIALS"]
    ):
        raise SystemExit("Задайте отдельный WEB_TOKEN из латинских символов и цифр.")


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
        choices=["demo", "config", "check", "gigachat", "test", "live"],
    )
    mode = parser.parse_args().mode
    if Path.cwd() != Path(__file__).resolve().parents[1]:
        raise SystemExit("Запустите команду из корня проекта.")
    db = local("ambitica.sqlite")
    if mode != "check":
        LOCAL.mkdir(mode=0o700, exist_ok=True)
    if mode == "config":
        configure()
        return
    values = settings() if mode in ("check", "gigachat", "live") else {}
    if mode in ("check", "gigachat"):
        web_password(values)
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

    uvicorn.run("apps.api.main:app", host="127.0.0.1", port=8000, access_log=False)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
