"""Retirada única y reversible del catálogo operativo, sin borrar registros históricos."""
import os

RESET_ID = "20261124-catalogos-v1"

def apply_once(db, pg, requested):
    if requested != RESET_ID:
        return None
    # La inicialización ya está serializada en PostgreSQL. La marca y los cambios
    # se confirman juntos con la transacción de initialize().
    db.run("CREATE TABLE IF NOT EXISTS catalog_reset_runs (token TEXT PRIMARY KEY)")
    if not db.run("INSERT INTO catalog_reset_runs(token) VALUES(?) ON CONFLICT DO NOTHING",RESET_ID).rowcount:
        return None
    counts = {
        "departamentos": db.run("UPDATE iam_departments SET active=0,deleted=1 WHERE deleted=0").rowcount,
        "clasificaciones": db.run("UPDATE classification_catalog SET archived=1,revision=revision+1 WHERE archived=0").rowcount,
        "opciones_cierre": db.run("UPDATE closure_options SET active=0 WHERE active=1").rowcount,
    }
    assert not db.one("SELECT id FROM iam_departments WHERE deleted=0")
    assert not db.one("SELECT code FROM classification_catalog WHERE archived=0")
    assert not db.one("SELECT code FROM closure_options WHERE active=1")
    return counts
