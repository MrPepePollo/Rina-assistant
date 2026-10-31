"""Pruebas de las copias diarias de la base de datos."""
import datetime
import shutil
import sqlite3
import stat

import pytest

from memory.backups import BackupError, backup_database
from memory.store import MemoryStore

DAY = datetime.date(2026, 10, 31)


@pytest.fixture
def store(tmp_path):
    memory = MemoryStore(str(tmp_path / "rina.db"))
    memory.add_message("s", "user", "hola", "es")
    yield memory
    memory.close()


def copy_of(store, tmp_path, keep=7, today=DAY):
    return backup_database(store.path, tmp_path / "backups", keep, today=today)


def test_la_copia_se_puede_abrir_y_tiene_los_datos(store, tmp_path):
    copy = copy_of(store, tmp_path)
    assert copy.name == "rina-2026-10-31.db"
    db = sqlite3.connect(copy)
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("SELECT text FROM messages").fetchall() == [("hola",)]
    db.close()


def test_incluye_lo_que_aun_esta_en_el_wal(store, tmp_path):
    """Con Rina abierta, lo último escrito todavía no ha pasado al archivo principal."""
    assert (tmp_path / "rina.db-wal").stat().st_size > 0
    store.add_message("s", "user", "recien escrito", "es")
    db = sqlite3.connect(copy_of(store, tmp_path))
    assert ("recien escrito",) in db.execute("SELECT text FROM messages").fetchall()
    db.close()


def test_funciona_mientras_otra_conexion_tiene_una_transaccion_abierta(store, tmp_path):
    store.db.execute("INSERT INTO settings (key, value) VALUES ('sin_confirmar', '1')")
    copy = copy_of(store, tmp_path)
    store.db.rollback()
    db = sqlite3.connect(copy)
    assert db.execute("SELECT count(*) FROM settings WHERE key = 'sin_confirmar'").fetchone()[0] == 0
    db.close()


def test_queda_en_un_solo_archivo(store, tmp_path):
    copy = copy_of(store, tmp_path)
    assert [path.name for path in copy.parent.iterdir()] == [copy.name]
    db = sqlite3.connect(copy)
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    db.close()


def test_permisos_privados(store, tmp_path):
    copy = copy_of(store, tmp_path)
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600
    assert stat.S_IMODE(copy.parent.stat().st_mode) == 0o700


def test_una_sola_copia_al_dia(store, tmp_path):
    first = copy_of(store, tmp_path)
    before = first.read_bytes()
    store.add_message("s", "user", "otro", "es")
    assert copy_of(store, tmp_path) is None
    assert first.read_bytes() == before


def test_conserva_solo_las_mas_recientes(store, tmp_path):
    for offset in range(5):
        copy_of(store, tmp_path, keep=3, today=DAY + datetime.timedelta(days=offset))
    names = sorted(path.name for path in (tmp_path / "backups").iterdir())
    assert names == ["rina-2026-11-02.db", "rina-2026-11-03.db", "rina-2026-11-04.db"]


def test_no_borra_archivos_ajenos(store, tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "rina-antes-de-migrar.db").write_text("mio")
    for offset in range(3):
        copy_of(store, tmp_path, keep=1, today=DAY + datetime.timedelta(days=offset))
    assert (folder / "rina-antes-de-migrar.db").read_text() == "mio"


def test_restaurar_una_copia(store, tmp_path):
    copy = copy_of(store, tmp_path)
    target = tmp_path / "restaurada" / "rina.db"
    target.parent.mkdir()
    shutil.copy(copy, target)
    restored = MemoryStore(str(target))
    assert [row["text"] for row in restored.db.execute("SELECT text FROM messages")] == ["hola"]
    restored.add_message("s", "user", "sigue funcionando", "es")
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    restored.close()


def test_sin_base_de_datos_no_hace_nada(tmp_path):
    assert backup_database(tmp_path / "no-existe.db", tmp_path / "backups", 7) is None
    assert backup_database(":memory:", tmp_path / "backups", 7) is None
    assert not (tmp_path / "backups").exists()


def test_una_base_danada_no_deja_copia_ni_borra_las_buenas(store, tmp_path):
    good = copy_of(store, tmp_path)
    broken = tmp_path / "danada.db"
    broken.write_bytes(b"esto no es una base de datos" * 200)
    with pytest.raises(sqlite3.DatabaseError):
        backup_database(broken, tmp_path / "backups", 1, today=DAY + datetime.timedelta(days=1))
    assert [path.name for path in good.parent.iterdir()] == [good.name]


def test_una_copia_que_no_pasa_la_comprobacion_se_descarta(store, tmp_path, monkeypatch):
    def fail(source, target):
        target.write_bytes(b"incompleta")
        raise BackupError("mal")

    monkeypatch.setattr("memory.backups._write_copy", fail)
    with pytest.raises(BackupError):
        copy_of(store, tmp_path)
    assert list((tmp_path / "backups").iterdir()) == []


def test_un_resto_de_una_copia_interrumpida_no_estorba(store, tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "rina-2026-10-31.db.tmp").write_text("resto")
    assert copy_of(store, tmp_path).exists()
    assert [path.name for path in folder.iterdir()] == ["rina-2026-10-31.db"]


async def test_un_fallo_de_la_copia_se_registra_y_no_detiene_el_vigilante(store, tmp_path, monkeypatch, caplog):
    import main

    def fail(*_):
        raise OSError(28, "sin espacio")

    monkeypatch.setattr(main, "backup_database", fail)
    await main.run_backup(store.path)
    assert "copia de seguridad" in caplog.text


async def test_el_backend_guarda_la_copia_junto_a_la_base_de_datos(store, tmp_path):
    import main

    await main.run_backup(store.path)
    assert len(list((tmp_path / "backups").glob("rina-*.db"))) == 1
