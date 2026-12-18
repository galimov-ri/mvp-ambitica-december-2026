import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from apps.api import main
from modules.data import store
from modules.data.catalog import parse_catalog
from tools.catalog import sample


@pytest.fixture(scope="session", autouse=True)
def isolated(tmp_path_factory):
    name = "test_" + uuid4().hex
    base = store.engine
    local = base.dialect.name == "sqlite"
    if local:
        target = tmp_path_factory.mktemp("db") / "test.sqlite"
        store.engine = store.make_engine(f"sqlite:///{target.as_posix()}")
    else:
        with base.begin() as conn:
            conn.exec_driver_sql("CREATE SCHEMA " + name)
        store.engine = create_engine(
            os.environ["DATABASE_URL"], connect_args={"options": "-c search_path=" + name}
        )
    cfg = Config("alembic.ini")
    try:
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        yield
    finally:
        store.engine.dispose()
        store.engine = base
        if not local:
            with base.begin() as conn:
                conn.exec_driver_sql("DROP SCHEMA " + name + " CASCADE")


@pytest.fixture(scope="session")
def raw():
    return sample()


@pytest.fixture()
def client(raw, monkeypatch):
    monkeypatch.setattr(main, "demo", True)
    monkeypatch.setenv("AMBITICA_AI", "local")
    store.publish(*parse_catalog(raw))
    with TestClient(main.app) as api:
        yield api


@pytest.fixture(autouse=True)
def offline_http(monkeypatch):
    # Имитации HTTP работают без внешних прокси и их необязательных транспортов.
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")
