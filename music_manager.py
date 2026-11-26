#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Proyecto integrador - catálogo musical (Etapa 1).

Dependencias: Python 3.10+ (solo biblioteca estándar).
Coloque U3_Songs.csv en la misma carpeta y ejecute:
    python music_manager.py                 # limpia CSV y crea la BD
    python music_manager.py --demo          # ejecuta pruebas demostrativas
    python music_manager.py --interactive   # abre el menú de la aplicación
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import secrets
import sqlite3
import unicodedata
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SOURCE = BASE_DIR / "U3_Songs.csv"
DEFAULT_CLEAN = BASE_DIR / "Songs_catalogo_limpio.csv"
DEFAULT_DB = BASE_DIR / "catalogo_musical.db"

COLUMN_TRANSLATION = {
    "title": "TITULO",
    "description": "DESCRIPCION",
    "appears on": "ALBUM",
    "artist": "ARTISTA",
    "writers": "COMPOSITORES",
    "producer": "PRODUCTOR",
    "released": "LANZAMIENTO",
    "streak": "RACHA",
}
STREAK_PATTERN = re.compile(r"^\s*(\d+)\s*weeks?\s*;\s*No\.\s*(\d+)\s*$", re.IGNORECASE)


def normalizar(texto: Any) -> str:
    """Normaliza texto para búsquedas sin distinguir mayúsculas ni acentos."""
    if texto is None:
        return ""
    value = unicodedata.normalize("NFKD", str(texto))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(value.casefold().strip().split())


def split_streak(valor: Optional[str]) -> tuple[Optional[int], Optional[int], str]:
    """Devuelve semanas, posición y estado sin inventar valores ausentes."""
    if valor is None or not str(valor).strip():
        return None, None, "Sin dato"
    value = str(valor).strip()
    match = STREAK_PATTERN.match(value)
    if match:
        return int(match.group(1)), int(match.group(2)), "En listas"
    key = normalizar(value)
    if key == "did not chart":
        return None, None, "No ingresó en listas"
    if key == "non-single":
        return None, None, "No publicado como sencillo"
    if key == "predates chart":
        return None, None, "Anterior a la lista"
    return None, None, f"Sin clasificar: {value}"


def clean_catalog(source: Path = DEFAULT_SOURCE, destination: Path = DEFAULT_CLEAN) -> dict[str, Any]:
    """Traduce encabezados, elimina DESCRIPCION, divide RACHA y deduplica."""
    if not source.exists():
        raise FileNotFoundError(f"No se encontró el archivo de origen: {source}")
    with source.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        original_headers = reader.fieldnames or []
        if not original_headers:
            raise ValueError("El CSV no contiene encabezados.")
        translated = [{COLUMN_TRANSLATION.get(h, h.upper()): (v.strip() if isinstance(v, str) else v)
                       for h, v in row.items()} for row in reader]

    row_count = len(translated)
    description_removed = "DESCRIPCION" in (translated[0].keys() if translated else [])
    # Eliminación solicitada: DESCRIPTION / DESCRIPCION no se conserva en el catálogo.
    for row in translated:
        row.pop("DESCRIPCION", None)

    processed: list[dict[str, Any]] = []
    for row in translated:
        weeks, position, status = split_streak(row.pop("RACHA", None))
        row["RACHA"] = weeks
        row["POSICION"] = position
        row["ESTADO_RACHA"] = status
        processed.append(row)

    null_streak_count = sum(1 for row in processed if row["ESTADO_RACHA"] == "Sin dato")
    # Consolidación por coincidencia exacta de todos los campos ya normalizados.
    unique_rows: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    fields = ["TITULO", "ALBUM", "ARTISTA", "COMPOSITORES", "PRODUCTOR", "LANZAMIENTO",
              "RACHA", "POSICION", "ESTADO_RACHA"]
    for row in processed:
        signature = tuple(row.get(field) for field in fields)
        if signature not in seen:
            seen.add(signature)
            unique_rows.append(row)

    output_fields = ["ID_PISTA"] + fields
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=output_fields)
        writer.writeheader()
        for index, row in enumerate(unique_rows, start=1):
            out = {key: row.get(key) for key in fields}
            out["ID_PISTA"] = index
            writer.writerow(out)

    state_counts: dict[str, int] = {}
    for row in unique_rows:
        state_counts[row["ESTADO_RACHA"]] = state_counts.get(row["ESTADO_RACHA"], 0) + 1
    return {
        "source_rows": row_count,
        "unique_rows": len(unique_rows),
        "duplicates_removed": row_count - len(unique_rows),
        "null_streak_raw": null_streak_count,
        "null_streak_unique": state_counts.get("Sin dato", 0),
        "headers_originales": original_headers,
        "headers_traducidos": [COLUMN_TRANSLATION.get(h, h.upper()) for h in original_headers],
        "headers_finales": output_fields,
        "description_removed": description_removed,
        "state_counts": state_counts,
        "unique_rows_data": unique_rows,
        "clean_path": str(destination),
    }


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS usuarios (
    usuario_id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    correo TEXT NOT NULL UNIQUE,
    contrasena_hash TEXT NOT NULL,
    fecha_nacimiento TEXT
);
CREATE TABLE IF NOT EXISTS artistas (
    artista_id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL UNIQUE,
    genero TEXT
);
CREATE TABLE IF NOT EXISTS albumes (
    album_id INTEGER PRIMARY KEY AUTOINCREMENT,
    artista_id INTEGER NOT NULL,
    nombre TEXT NOT NULL,
    fecha_lanzamiento TEXT,
    FOREIGN KEY (artista_id) REFERENCES artistas(artista_id),
    UNIQUE (artista_id, nombre)
);
CREATE TABLE IF NOT EXISTS pistas (
    pista_id INTEGER PRIMARY KEY,
    album_id INTEGER,
    nombre TEXT NOT NULL,
    duracion_segundos INTEGER,
    ruta_archivo TEXT,
    compositores TEXT,
    productor TEXT,
    lanzamiento TEXT,
    racha_semanas INTEGER,
    posicion_lista INTEGER,
    estado_racha TEXT NOT NULL,
    FOREIGN KEY (album_id) REFERENCES albumes(album_id)
);
CREATE TABLE IF NOT EXISTS listas_reproduccion (
    lista_id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL,
    nombre TEXT NOT NULL,
    fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(usuario_id),
    UNIQUE (usuario_id, nombre)
);
CREATE TABLE IF NOT EXISTS lista_pista (
    lista_id INTEGER NOT NULL,
    pista_id INTEGER NOT NULL,
    orden INTEGER NOT NULL CHECK (orden > 0),
    PRIMARY KEY (lista_id, pista_id),
    UNIQUE (lista_id, orden),
    FOREIGN KEY (lista_id) REFERENCES listas_reproduccion(lista_id) ON DELETE CASCADE,
    FOREIGN KEY (pista_id) REFERENCES pistas(pista_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS seguidores (
    usuario_id INTEGER NOT NULL,
    artista_id INTEGER NOT NULL,
    fecha_seguimiento TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (usuario_id, artista_id),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(usuario_id) ON DELETE CASCADE,
    FOREIGN KEY (artista_id) REFERENCES artistas(artista_id) ON DELETE CASCADE
);
-- Tablas adicionales para cubrir las funciones del inciso A.
CREATE TABLE IF NOT EXISTS favoritos (
    usuario_id INTEGER NOT NULL,
    pista_id INTEGER NOT NULL,
    fecha_agregado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (usuario_id, pista_id),
    FOREIGN KEY (usuario_id) REFERENCES usuarios(usuario_id) ON DELETE CASCADE,
    FOREIGN KEY (pista_id) REFERENCES pistas(pista_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS historial_reproduccion (
    historial_id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL,
    pista_id INTEGER NOT NULL,
    fecha_reproduccion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (usuario_id) REFERENCES usuarios(usuario_id) ON DELETE CASCADE,
    FOREIGN KEY (pista_id) REFERENCES pistas(pista_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_pistas_nombre ON pistas(nombre COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_artistas_nombre ON artistas(nombre COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_albumes_nombre ON albumes(nombre COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_historial_usuario_fecha ON historial_reproduccion(usuario_id, fecha_reproduccion DESC);
"""


@dataclass
class NodoLista:
    pista_id: int
    siguiente: Optional["NodoLista"] = None


class ListaEnlazada:
    """Lista enlazada simple para representar una lista de reproducción."""
    def __init__(self) -> None:
        self.cabeza: Optional[NodoLista] = None
        self.cola: Optional[NodoLista] = None
        self.longitud = 0

    def agregar(self, pista_id: int) -> None:
        nodo = NodoLista(pista_id)
        if self.cabeza is None:
            self.cabeza = nodo
        else:
            assert self.cola is not None
            self.cola.siguiente = nodo
        self.cola = nodo
        self.longitud += 1

    def recorrer(self) -> list[int]:
        resultado: list[int] = []
        actual = self.cabeza
        while actual is not None:
            resultado.append(actual.pista_id)
            actual = actual.siguiente
        return resultado


class PilaHistorial:
    """Pila LIFO: la reproducción más reciente se consulta primero."""
    def __init__(self) -> None:
        self._items: list[int] = []

    def push(self, pista_id: int) -> None:
        self._items.append(pista_id)

    def pop(self) -> Optional[int]:
        return self._items.pop() if self._items else None

    def peek(self) -> Optional[int]:
        return self._items[-1] if self._items else None

    def to_list(self) -> list[int]:
        return list(reversed(self._items))


class ColaReproduccion:
    """Cola FIFO de próximas canciones."""
    def __init__(self) -> None:
        self._items: deque[int] = deque()

    def encolar(self, pista_id: int) -> None:
        self._items.append(pista_id)

    def desencolar(self) -> Optional[int]:
        return self._items.popleft() if self._items else None

    def __len__(self) -> int:
        return len(self._items)


@dataclass
class NodoABB:
    clave: str
    pistas: list[dict[str, Any]]
    izquierda: Optional["NodoABB"] = None
    derecha: Optional["NodoABB"] = None


class ArbolBinarioBusqueda:
    """ABB de títulos; se construye por medianas para mantener equilibrio."""
    def __init__(self, songs: list[dict[str, Any]]) -> None:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for song in songs:
            grouped.setdefault(normalizar(song["nombre"]), []).append(song)
        keys = sorted(grouped)
        self.raiz = self._build(keys, grouped, 0, len(keys) - 1)

    def _build(self, keys: list[str], grouped: dict[str, list[dict[str, Any]]], lo: int, hi: int) -> Optional[NodoABB]:
        if lo > hi:
            return None
        mid = (lo + hi) // 2
        key = keys[mid]
        node = NodoABB(key, grouped[key])
        node.izquierda = self._build(keys, grouped, lo, mid - 1)
        node.derecha = self._build(keys, grouped, mid + 1, hi)
        return node

    def buscar(self, titulo: str) -> list[dict[str, Any]]:
        key = normalizar(titulo)
        return self._search(self.raiz, key)

    def _search(self, node: Optional[NodoABB], key: str) -> list[dict[str, Any]]:
        if node is None:
            return []
        if key == node.clave:
            return node.pistas
        if key < node.clave:
            return self._search(node.izquierda, key)
        return self._search(node.derecha, key)

    def recorrido_inorden(self) -> list[str]:
        result: list[str] = []
        def visit(node: Optional[NodoABB]) -> None:
            if node is None:
                return
            visit(node.izquierda)
            result.append(node.clave)
            visit(node.derecha)
        visit(self.raiz)
        return result


def quicksort(items: list[Any], key: Callable[[Any], Any]) -> list[Any]:
    """Quicksort recursivo: promedio O(n log n), peor caso O(n^2)."""
    if len(items) <= 1:
        return items[:]
    pivot = key(items[len(items) // 2])
    less = [item for item in items if key(item) < pivot]
    equal = [item for item in items if key(item) == pivot]
    greater = [item for item in items if key(item) > pivot]
    return quicksort(less, key) + equal + quicksort(greater, key)


def binary_search_title(sorted_songs: list[dict[str, Any]], title: str) -> list[dict[str, Any]]:
    """Búsqueda binaria exacta sobre una lista previamente ordenada por título."""
    target = normalizar(title)
    low, high = 0, len(sorted_songs)
    while low < high:
        mid = (low + high) // 2
        current = normalizar(sorted_songs[mid]["nombre"])
        if current < target:
            low = mid + 1
        else:
            high = mid
    result: list[dict[str, Any]] = []
    i = low
    while i < len(sorted_songs) and normalizar(sorted_songs[i]["nombre"]) == target:
        result.append(sorted_songs[i])
        i += 1
    return result


class MusicApp:
    def __init__(self, db_path: str | Path = DEFAULT_DB) -> None:
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_SQL)
        self.history_stack = PilaHistorial()
        self.play_queue = ColaReproduccion()
        self._songs_cache: list[dict[str, Any]] = []
        self._index_artist: dict[str, set[int]] = {}
        self._index_album: dict[str, set[int]] = {}

    def close(self) -> None:
        self.conn.close()

    def import_catalog(self, clean_csv: Path = DEFAULT_CLEAN) -> int:
        count = self.conn.execute("SELECT COUNT(*) FROM pistas").fetchone()[0]
        if count:
            self.rebuild_search_indexes()
            return count
        with clean_csv.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                artist_name = row["ARTISTA"].strip()
                album_name = row["ALBUM"].strip()
                self.conn.execute("INSERT OR IGNORE INTO artistas(nombre, genero) VALUES (?, NULL)", (artist_name,))
                artist_id = self.conn.execute("SELECT artista_id FROM artistas WHERE nombre = ?", (artist_name,)).fetchone()[0]
                self.conn.execute(
                    "INSERT OR IGNORE INTO albumes(artista_id, nombre, fecha_lanzamiento) VALUES (?, ?, ?)",
                    (artist_id, album_name, None),  # el CSV mezcla fecha y sello; no se guarda como fecha normalizada
                )
                album_id = self.conn.execute(
                    "SELECT album_id FROM albumes WHERE artista_id = ? AND nombre = ?", (artist_id, album_name)
                ).fetchone()[0]
                self.conn.execute("""INSERT INTO pistas
                    (pista_id, album_id, nombre, duracion_segundos, ruta_archivo, compositores, productor,
                     lanzamiento, racha_semanas, posicion_lista, estado_racha)
                    VALUES (?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?)""",
                    (int(row["ID_PISTA"]), album_id, row["TITULO"], row.get("COMPOSITORES"), row.get("PRODUCTOR"),
                     row.get("LANZAMIENTO"), int(row["RACHA"]) if row.get("RACHA") else None,
                     int(row["POSICION"]) if row.get("POSICION") else None, row["ESTADO_RACHA"]),
                )
        self.conn.commit()
        self.rebuild_search_indexes()
        return self.conn.execute("SELECT COUNT(*) FROM pistas").fetchone()[0]

    def all_songs(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("""SELECT p.pista_id AS id, p.nombre, p.duracion_segundos,
            p.ruta_archivo, p.compositores, p.productor, p.lanzamiento, p.racha_semanas,
            p.posicion_lista, p.estado_racha, a.nombre AS artista, al.nombre AS album
            FROM pistas p LEFT JOIN albumes al ON p.album_id=al.album_id
            LEFT JOIN artistas a ON al.artista_id=a.artista_id""").fetchall()
        return [dict(row) for row in rows]

    def rebuild_search_indexes(self) -> None:
        """Precalcula índices en memoria; se reconstruyen tras importar o registrar pistas."""
        self._songs_cache = self.all_songs()
        self._index_artist = {}
        self._index_album = {}
        for song in self._songs_cache:
            self._index_artist.setdefault(normalizar(song["artista"]), set()).add(song["id"])
            self._index_album.setdefault(normalizar(song["album"]), set()).add(song["id"])

    @staticmethod
    def password_hash(password: str, salt: Optional[bytes] = None) -> str:
        salt = salt or secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 180_000)
        return salt.hex() + ":" + digest.hex()

    def registrar_usuario(self, nombre: str, correo: str, password: str, fecha_nacimiento: Optional[str] = None) -> int:
        if not nombre.strip() or "@" not in correo or len(password) < 8:
            raise ValueError("Proporcione nombre, correo válido y contraseña de al menos 8 caracteres.")
        cur = self.conn.execute("INSERT INTO usuarios(nombre, correo, contrasena_hash, fecha_nacimiento) VALUES (?, ?, ?, ?)",
                                (nombre.strip(), correo.strip().lower(), self.password_hash(password), fecha_nacimiento))
        user_id = cur.lastrowid
        if user_id is None:
            self.conn.rollback()
            raise RuntimeError("SQLite no devolvió el identificador del usuario registrado.")
        self.conn.commit()
        return user_id

    def registrar_cancion(self, titulo: str, artista: str, album: str, compositores: str = "",
                          productor: str = "", lanzamiento: str = "") -> int:
        if not titulo.strip() or not artista.strip() or not album.strip():
            raise ValueError("Título, artista y álbum son obligatorios.")
        self.conn.execute("INSERT OR IGNORE INTO artistas(nombre) VALUES (?)", (artista.strip(),))
        artist_id = self.conn.execute("SELECT artista_id FROM artistas WHERE nombre=?", (artista.strip(),)).fetchone()[0]
        self.conn.execute("INSERT OR IGNORE INTO albumes(artista_id, nombre, fecha_lanzamiento) VALUES (?, ?, ?)",
                          (artist_id, album.strip(), lanzamiento or None))
        album_id = self.conn.execute("SELECT album_id FROM albumes WHERE artista_id=? AND nombre=?",
                                     (artist_id, album.strip())).fetchone()[0]
        cur = self.conn.execute("""INSERT INTO pistas(album_id, nombre, compositores, productor, lanzamiento,
                          duracion_segundos, ruta_archivo, estado_racha) VALUES (?, ?, ?, ?, ?, NULL, NULL, 'Sin dato')""",
                                (album_id, titulo.strip(), compositores.strip(), productor.strip(), lanzamiento.strip()))
        track_id = cur.lastrowid
        if track_id is None:
            self.conn.rollback()
            raise RuntimeError("SQLite no devolvió el identificador de la canción registrada.")
        self.conn.commit()
        self.rebuild_search_indexes()
        return track_id

    def busqueda_avanzada(self, termino: str = "", artista: str = "", album: str = "",
                          compositor: str = "", productor: str = "", posicion_max: Optional[int] = None) -> list[dict[str, Any]]:
        """Filtra con intersección de candidatos e indexación exacta; ordena por relevancia."""
        songs = self._songs_cache or self.all_songs()
        candidates = {song["id"] for song in songs}
        if artista.strip():
            exact = self._index_artist.get(normalizar(artista))
            if exact is not None:
                candidates &= exact
            else:
                candidates &= {s["id"] for s in songs if normalizar(artista) in normalizar(s["artista"])}
        if album.strip():
            exact = self._index_album.get(normalizar(album))
            if exact is not None:
                candidates &= exact
            else:
                candidates &= {s["id"] for s in songs if normalizar(album) in normalizar(s["album"])}
        query = normalizar(termino)
        comp = normalizar(compositor)
        prod = normalizar(productor)
        results: list[dict[str, Any]] = []
        for song in songs:
            if song["id"] not in candidates:
                continue
            fields = [normalizar(song["nombre"]), normalizar(song["artista"]), normalizar(song["album"]),
                      normalizar(song["compositores"]), normalizar(song["productor"])]
            if query and not any(query in field for field in fields):
                continue
            if comp and comp not in fields[3]:
                continue
            if prod and prod not in fields[4]:
                continue
            if posicion_max is not None and (song["posicion_lista"] is None or song["posicion_lista"] > posicion_max):
                continue
            score = 0
            if query:
                score += 100 if fields[0] == query else 80 if query in fields[0] else 60 if query in fields[1] else 40 if query in fields[2] else 20
            if artista.strip(): score += 30
            if album.strip(): score += 20
            if comp: score += 10
            if prod: score += 10
            song["relevancia"] = score
            results.append(song)
        return quicksort(results, key=lambda s: (-s["relevancia"], normalizar(s["nombre"]), s["id"]))

    def crear_lista(self, usuario_id: int, nombre: str, pista_ids: Iterable[int]) -> tuple[int, ListaEnlazada]:
        ids = list(dict.fromkeys(int(x) for x in pista_ids))
        if not ids:
            raise ValueError("La lista debe contener al menos una pista.")
        cur = self.conn.execute("INSERT INTO listas_reproduccion(usuario_id, nombre) VALUES (?, ?)", (usuario_id, nombre.strip()))
        list_id = cur.lastrowid
        if list_id is None:
            self.conn.rollback()
            raise RuntimeError("SQLite no devolvió el identificador de la lista creada.")
        linked = ListaEnlazada()
        for order, track_id in enumerate(ids, start=1):
            exists = self.conn.execute("SELECT 1 FROM pistas WHERE pista_id=?", (track_id,)).fetchone()
            if not exists:
                raise ValueError(f"La pista {track_id} no existe.")
            self.conn.execute("INSERT INTO lista_pista(lista_id, pista_id, orden) VALUES (?, ?, ?)", (list_id, track_id, order))
            linked.agregar(track_id)
        self.conn.commit()
        return list_id, linked

    def encolar_reproduccion(self, pista_ids: Iterable[int]) -> None:
        known = {s["id"] for s in self.all_songs()}
        for track_id in pista_ids:
            if int(track_id) not in known:
                raise ValueError(f"No existe la pista {track_id}.")
            self.play_queue.encolar(int(track_id))

    def reproducir_siguiente(self, usuario_id: int) -> Optional[dict[str, Any]]:
        track_id = self.play_queue.desencolar()
        if track_id is None:
            return None
        song = next((s for s in self.all_songs() if s["id"] == track_id), None)
        if song is None:
            return None
        self.history_stack.push(track_id)
        self.conn.execute("INSERT INTO historial_reproduccion(usuario_id, pista_id) VALUES (?, ?)", (usuario_id, track_id))
        self.conn.commit()
        song["modo"] = "simulado" if not song["ruta_archivo"] else "archivo local disponible"
        return song

    def historial(self, usuario_id: int, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.conn.execute("""SELECT h.fecha_reproduccion, p.pista_id AS id, p.nombre,
            a.nombre AS artista FROM historial_reproduccion h JOIN pistas p ON h.pista_id=p.pista_id
            LEFT JOIN albumes al ON p.album_id=al.album_id LEFT JOIN artistas a ON al.artista_id=a.artista_id
            WHERE h.usuario_id=? ORDER BY h.historial_id DESC LIMIT ?""", (usuario_id, limit)).fetchall()
        return [dict(row) for row in rows]

    def agregar_favorito(self, usuario_id: int, pista_id: int) -> None:
        self.conn.execute("INSERT OR IGNORE INTO favoritos(usuario_id, pista_id) VALUES (?, ?)", (usuario_id, pista_id))
        self.conn.commit()

    def listar_favoritos(self, usuario_id: int) -> list[dict[str, Any]]:
        rows = self.conn.execute("""SELECT p.pista_id AS id, p.nombre, a.nombre AS artista
            FROM favoritos f JOIN pistas p ON f.pista_id=p.pista_id LEFT JOIN albumes al ON p.album_id=al.album_id
            LEFT JOIN artistas a ON al.artista_id=a.artista_id WHERE f.usuario_id=? ORDER BY p.nombre""", (usuario_id,)).fetchall()
        return [dict(row) for row in rows]

    def seguir_artista(self, usuario_id: int, artista_id: int) -> None:
        self.conn.execute("INSERT OR IGNORE INTO seguidores(usuario_id, artista_id) VALUES (?, ?)", (usuario_id, artista_id))
        self.conn.commit()


def recursive_menu(options: list[str], index: int = 0) -> None:
    """Imprime el menú mediante recursividad (caso base: se agotan opciones)."""
    if index >= len(options):
        return
    print(options[index])
    recursive_menu(options, index + 1)


def run_demo(clean_path: Path = DEFAULT_CLEAN) -> list[str]:
    """Prueba de los ocho casos de uso y estructuras requeridas en una BD temporal."""
    app = MusicApp(":memory:")
    app.import_catalog(clean_path)
    results: list[str] = []
    # 1. Registro de una canción (metadatos, sin audio inventado).
    test_track = app.registrar_cancion("Pista de demostración", "Artista de prueba", "Álbum de prueba")
    assert test_track > 0
    results.append("Caso 1 - Registrar canción: correcto")
    # Usuario de prueba necesario para listas, historial y favoritos.
    user_id = app.registrar_usuario("Usuario de prueba", "prueba@example.com", "ClaveSegura123", "2000-01-01")
    # 2. Búsqueda simple y avanzada.
    found = app.busqueda_avanzada(termino="Shop Around", artista="Smokey Robinson and the Miracles")
    assert found and found[0]["nombre"] == "Shop Around"
    results.append("Caso 2 - Buscar canciones / búsqueda avanzada: correcto")
    # 3. Crear lista enlazada y persistir su relación.
    sample = app.all_songs()[:3]
    list_id, linked = app.crear_lista(user_id, "Favoritas de prueba", [s["id"] for s in sample])
    assert len(linked.recorrer()) == 3 and list_id > 0
    results.append("Caso 3 - Crear lista de reproducción: correcto (lista enlazada)")
    # 4. Cola FIFO y reproducción simulada, con pila de historial.
    app.encolar_reproduccion([s["id"] for s in sample[:2]])
    played = app.reproducir_siguiente(user_id)
    assert played is not None and played["modo"] == "simulado"
    results.append("Caso 4 - Reproducir canción: correcto (cola FIFO; audio simulado)")
    # 5. Historial persistente y pila LIFO.
    assert len(app.historial(user_id)) == 1 and app.history_stack.peek() == sample[0]["id"]
    results.append("Caso 5 - Historial de reproducción: correcto (pila LIFO)")
    # 6. Favoritos.
    app.agregar_favorito(user_id, sample[1]["id"])
    assert len(app.listar_favoritos(user_id)) == 1
    results.append("Caso 6 - Favoritos: correcto")
    # 7. Ordenamiento QuickSort.
    sorted_songs = quicksort(app.all_songs(), key=lambda s: (normalizar(s["nombre"]), s["id"]))
    assert len(sorted_songs) == len(app.all_songs())
    assert [normalizar(s["nombre"]) for s in sorted_songs] == sorted(normalizar(s["nombre"]) for s in sorted_songs)
    results.append("Caso 7 - Ordenamiento QuickSort: correcto")
    # 8. Búsqueda binaria y árbol binario de búsqueda.
    binary = binary_search_title(sorted_songs, "Shop Around")
    tree = ArbolBinarioBusqueda(app.all_songs())
    tree_result = tree.buscar("Shop Around")
    assert binary and tree_result
    results.append("Caso 8 - Búsqueda binaria y árbol binario: correcto")
    app.close()
    return results


def interactive(clean_path: Path, db_path: Path) -> None:
    app = MusicApp(db_path)
    app.import_catalog(clean_path)
    print("\nCATÁLOGO MUSICAL - PROYECTO INTEGRADOR ETAPA 1")
    print("Registre un usuario para habilitar listas, historial y favoritos.")
    name = input("Nombre: ").strip()
    email = input("Correo: ").strip()
    password = input("Contraseña (mínimo 8 caracteres): ").strip()
    birth = input("Fecha de nacimiento (AAAA-MM-DD, opcional): ").strip() or None
    try:
        user_id = app.registrar_usuario(name, email, password, birth)
    except (ValueError, sqlite3.IntegrityError) as exc:
        print(f"No se pudo registrar el usuario: {exc}")
        app.close()
        return

    options = [
        "1. Registrar canción", "2. Buscar canciones (búsqueda avanzada)",
        "3. Crear lista de reproducción", "4. Agregar a cola y reproducir",
        "5. Consultar historial", "6. Agregar y consultar favoritos",
        "7. Ordenar catálogo (QuickSort)", "8. Buscar por búsqueda binaria y ABB", "0. Salir"
    ]
    try:
        while True:
            print("\n--- MENÚ ---")
            recursive_menu(options)
            choice = input("Seleccione una opción: ").strip()
            try:
                if choice == "0":
                    break
                elif choice == "1":
                    new_id = app.registrar_cancion(input("Título: "), input("Artista: "), input("Álbum: "),
                                                   input("Compositores: "), input("Productor: "), input("Lanzamiento: "))
                    print(f"Canción registrada con ID {new_id}.")
                elif choice == "2":
                    term = input("Término: "); artist = input("Artista (opcional): "); album = input("Álbum (opcional): ")
                    results = app.busqueda_avanzada(term, artist, album)
                    for song in results[:30]: print(f'{song["id"]}: {song["nombre"]} - {song["artista"]} | {song["album"]}')
                    print(f"Resultados: {len(results)}")
                elif choice == "3":
                    print("Pistas disponibles:")
                    for song in app.all_songs()[:20]: print(f'{song["id"]}: {song["nombre"]} - {song["artista"]}')
                    ids = [int(x.strip()) for x in input("IDs separados por coma: ").split(",") if x.strip()]
                    list_id, linked = app.crear_lista(user_id, input("Nombre de la lista: "), ids)
                    print(f"Lista {list_id} creada. Orden de pistas: {linked.recorrer()}")
                elif choice == "4":
                    ids = [int(x.strip()) for x in input("IDs para la cola, separados por coma: ").split(",") if x.strip()]
                    app.encolar_reproduccion(ids)
                    played = app.reproducir_siguiente(user_id)
                    if played: print(f'Reproducción {played["modo"]}: {played["nombre"]} - {played["artista"]}')
                    else: print("La cola está vacía.")
                elif choice == "5":
                    for row in app.historial(user_id): print(f'{row["fecha_reproduccion"]}: {row["nombre"]} - {row["artista"]}')
                elif choice == "6":
                    track_id = int(input("ID de canción para agregar a favoritos: "))
                    app.agregar_favorito(user_id, track_id)
                    for row in app.listar_favoritos(user_id): print(f'{row["id"]}: {row["nombre"]} - {row["artista"]}')
                elif choice == "7":
                    ordered = quicksort(app.all_songs(), key=lambda s: (normalizar(s["nombre"]), s["id"]))
                    for song in ordered[:30]: print(f'{song["nombre"]} - {song["artista"]}')
                    print(f"Catálogo ordenado: {len(ordered)} pistas.")
                elif choice == "8":
                    title = input("Título exacto: ")
                    songs = app.all_songs()
                    ordered = quicksort(songs, key=lambda s: (normalizar(s["nombre"]), s["id"]))
                    binary = binary_search_title(ordered, title)
                    tree = ArbolBinarioBusqueda(songs).buscar(title)
                    print(f"Búsqueda binaria: {len(binary)} coincidencia(s). ABB: {len(tree)} coincidencia(s).")
                    for song in binary: print(f'{song["id"]}: {song["nombre"]} - {song["artista"]}')
                else:
                    print("Opción no válida.")
            except (ValueError, sqlite3.Error) as exc:
                print(f"No se pudo completar la operación: {exc}")
    finally:
        app.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Aplicación de gestión musical - Etapas 1 y 2")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="CSV original")
    parser.add_argument("--clean", type=Path, default=DEFAULT_CLEAN, help="CSV limpio de salida")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Base de datos SQLite")
    parser.add_argument("--demo", action="store_true", help="Ejecuta las ocho pruebas demostrativas")
    parser.add_argument("--interactive", action="store_true", help="Abre el menú interactivo")
    parser.add_argument("--player", action="store_true", help="Abre el reproductor gráfico de Etapa 2")
    args = parser.parse_args()
    stats = clean_catalog(args.source, args.clean)
    print(f"Catálogo limpio: {stats['unique_rows']} canciones; duplicados eliminados: {stats['duplicates_removed']}.")
    app = MusicApp(args.db)
    imported = app.import_catalog(args.clean)
    artists = app.conn.execute("SELECT COUNT(*) FROM artistas").fetchone()[0]
    albums = app.conn.execute("SELECT COUNT(*) FROM albumes").fetchone()[0]
    app.close()
    print(f"Base de datos lista: {imported} pistas, {artists} artistas y {albums} álbumes.")
    if args.player:
        from music_player_gui import launch_player
        launch_player()
        return
    if args.demo:
        for result in run_demo(args.clean): print("[OK] " + result)
    if args.interactive:
        interactive(args.clean, args.db)


if __name__ == "__main__":
    main()
