#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproductor musical con Tkinter y pygame.mixer (Proyecto Integrador, Etapa 2).

Uso desde la carpeta del proyecto:
    python music_manager.py --player

"""
from __future__ import annotations

import os
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional

try:
    import pygame
    import pygame.mixer
except ImportError as exc:  # Permite mostrar una instalación clara en lugar de un traceback.
    pygame = None  # type: ignore[assignment]
    PYGAME_IMPORT_ERROR = exc
else:
    PYGAME_IMPORT_ERROR = None

try:
    from mutagen import File as AudioFile
except ImportError:
    AudioFile = None  # type: ignore[assignment,misc]

SUPPORTED_EXTENSIONS = (".mp3", ".wav", ".ogg")


class MusicPlayerApp:
    """Interfaz gráfica y controlador de una lista local de archivos de música."""

    def __init__(self, root: tk.Tk) -> None:
        if pygame is None:
            raise RuntimeError(
                "No se encontró pygame. Instálalo con: python -m pip install pygame"
            ) from PYGAME_IMPORT_ERROR

        self.root = root
        self.root.title("Reproductor musical | Proyecto Integrador - Etapa 2")
        self.root.geometry("820x600")
        self.root.minsize(720, 540)
        self.root.configure(bg="#101a2b")

        self.song_paths: list[str] = []
        self.current_index: Optional[int] = None
        self.current_duration = 0.0
        self.elapsed_before_pause = 0.0
        self.play_started_at: Optional[float] = None
        self.playback_active = False
        self.paused = False
        self.closing = False

        try:
            pygame.mixer.init()
            pygame.mixer.music.set_volume(0.70)
        except pygame.error as exc:
            raise RuntimeError(
                "No fue posible inicializar el audio. Verifica la salida de sonido "
                f"y que el dispositivo esté disponible. Detalle: {exc}"
            ) from exc

        self._build_interface()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._tick()

    def _build_interface(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TButton", font=("Segoe UI", 10), padding=8)
        style.configure("TLabel", background="#101a2b", foreground="#e8eef7", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI", 20, "bold"), foreground="#61d6c5")
        style.configure("Sub.TLabel", foreground="#aebbd0", font=("Segoe UI", 9))

        header = tk.Frame(self.root, bg="#101a2b", padx=24, pady=18)
        header.pack(fill="x")
        ttk.Label(header, text="REPRODUCTOR MUSICAL", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text="Proyecto Integrador · Etapa 2", style="Sub.TLabel").pack(anchor="w", pady=(3, 0))

        folder_row = tk.Frame(self.root, bg="#101a2b", padx=24)
        folder_row.pack(fill="x", pady=(0, 12))
        ttk.Button(folder_row, text="Seleccionar carpeta", command=self.load_folder).pack(side="left")
        self.folder_label = ttk.Label(folder_row, text="Ninguna carpeta seleccionada", style="Sub.TLabel")
        self.folder_label.pack(side="left", padx=12)

        body = tk.Frame(self.root, bg="#18263b", padx=18, pady=16)
        body.pack(fill="both", expand=True, padx=24, pady=(0, 16))
        tk.Label(body, text="LISTA DE REPRODUCCIÓN", bg="#18263b", fg="#61d6c5",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 8))

        list_frame = tk.Frame(body, bg="#18263b")
        list_frame.pack(fill="both", expand=True)
        self.song_list = tk.Listbox(
            list_frame, font=("Segoe UI", 10), bg="#0d1726", fg="#e8eef7",
            selectbackground="#167e83", selectforeground="white", relief="flat",
            activestyle="none", height=12, highlightthickness=0,
        )
        self.song_list.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.song_list.yview)
        scrollbar.pack(side="right", fill="y")
        self.song_list.configure(yscrollcommand=scrollbar.set)
        self.song_list.bind("<<ListboxSelect>>", self.select_song)

        current = tk.Frame(body, bg="#18263b", pady=14)
        current.pack(fill="x")
        tk.Label(current, text="REPRODUCIENDO / SELECCIONADA", bg="#18263b", fg="#aebbd0",
                 font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.title_label = tk.Label(current, text="Ninguna canción seleccionada", bg="#18263b",
                                    fg="white", font=("Segoe UI", 13, "bold"), anchor="w")
        self.title_label.pack(fill="x", pady=(4, 7))
        self.time_label = tk.Label(current, text="00:00 / 00:00", bg="#18263b", fg="#61d6c5",
                                   font=("Consolas", 11, "bold"))
        self.time_label.pack(anchor="w")

        controls = tk.Frame(body, bg="#18263b")
        controls.pack(fill="x", pady=(4, 0))
        button_specs = [
            ("Anterior", self.previous_song),
            ("Reproducir", self.play_song),
            ("Pausar", self.pause_song),
            ("Detener", self.stop_song),
            ("Siguiente", self.next_song),
        ]
        for label, command in button_specs:
            ttk.Button(controls, text=label, command=command).pack(side="left", padx=(0, 7))

        volume_row = tk.Frame(body, bg="#18263b", pady=12)
        volume_row.pack(fill="x")
        tk.Label(volume_row, text="Volumen", bg="#18263b", fg="#e8eef7",
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        self.volume_value = tk.DoubleVar(value=70)
        self.volume_scale = tk.Scale(
            volume_row, from_=0, to=100, orient="horizontal", variable=self.volume_value,
            command=self.set_volume, bg="#18263b", fg="#e8eef7", troughcolor="#31445f",
            highlightthickness=0, length=260, showvalue=True,
        )
        self.volume_scale.pack(side="left", padx=12)
        self.status_label = ttk.Label(volume_row, text="Listo para cargar música", style="Sub.TLabel")
        self.status_label.pack(side="right")

        footer = tk.Label(self.root, text="Formatos admitidos: MP3 · WAV · OGG",
                          bg="#101a2b", fg="#8292aa", font=("Segoe UI", 8))
        footer.pack(pady=(0, 10))

    def load_folder(self) -> None:
        """Abre un selector de carpetas y carga archivos de audio compatibles."""
        folder = filedialog.askdirectory(title="Selecciona la carpeta de música")
        if not folder:
            return
        try:
            files = [
                os.path.join(folder, name)
                for name in os.listdir(folder)
                if os.path.isfile(os.path.join(folder, name))
                and os.path.splitext(name)[1].lower() in SUPPORTED_EXTENSIONS
            ]
        except OSError as exc:
            messagebox.showerror("Error al leer carpeta", str(exc))
            return

        files.sort(key=lambda path: os.path.basename(path).casefold())
        self.stop_song()
        self.song_paths = files
        self.current_index = None
        self.song_list.delete(0, tk.END)
        for path in self.song_paths:
            self.song_list.insert(tk.END, os.path.basename(path))
        self.folder_label.configure(text=folder)
        self.title_label.configure(text="Ninguna canción seleccionada")
        self.time_label.configure(text="00:00 / 00:00")
        self.status_label.configure(text=f"{len(files)} archivo(s) de audio")
        if not files:
            messagebox.showinfo(
                "Carpeta sin canciones",
                "No se encontraron archivos MP3, WAV u OGG en la carpeta seleccionada.",
            )

    def select_song(self, _event: object = None) -> None:
        selection = self.song_list.curselection()
        if not selection:
            return
        index = int(selection[0])
        if index != self.current_index:
            self.stop_song()
        self.current_index = index
        path = self.song_paths[index]
        self.current_duration = self._read_duration(path)
        self.title_label.configure(text=os.path.basename(path))
        self.time_label.configure(text=f"00:00 / {self._format_time(self.current_duration)}")
        self.status_label.configure(text="Canción seleccionada")

    def _read_duration(self, path: str) -> float:
        """Obtiene duración con Mutagen; usa pygame.Sound como alternativa."""
        if AudioFile is not None:
            try:
                audio = AudioFile(path)
                if audio is not None and getattr(audio, "info", None) is not None:
                    return max(0.0, float(audio.info.length))
            except Exception:
                pass
        try:
            return max(0.0, float(pygame.mixer.Sound(path).get_length()))
        except Exception:
            return 0.0

    @staticmethod
    def _format_time(seconds: float) -> str:
        seconds = max(0, int(seconds))
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def _selected_index(self) -> Optional[int]:
        selected = self.song_list.curselection()
        if selected:
            return int(selected[0])
        return self.current_index

    def play_song(self) -> None:
        index = self._selected_index()
        if index is None or not self.song_paths:
            messagebox.showinfo("Selecciona una canción", "Primero carga una carpeta y selecciona una canción.")
            return
        if index != self.current_index:
            self.current_index = index
            self.current_duration = self._read_duration(self.song_paths[index])
            self.title_label.configure(text=os.path.basename(self.song_paths[index]))
        if self.paused and self.current_index == index:
            pygame.mixer.music.unpause()
            self.paused = False
            self.playback_active = True
            self.play_started_at = time.monotonic()
            self.status_label.configure(text="Reproduciendo")
            return
        try:
            pygame.mixer.music.load(self.song_paths[index])
            # pygame puede restablecer el volumen al cargar una pista nueva.
            pygame.mixer.music.set_volume(float(self.volume_value.get()) / 100.0)
            pygame.mixer.music.play()
        except pygame.error as exc:
            messagebox.showerror("No se pudo reproducir", f"No fue posible abrir el archivo de audio:\n{exc}")
            self.playback_active = False
            return
        self.elapsed_before_pause = 0.0
        self.play_started_at = time.monotonic()
        self.playback_active = True
        self.paused = False
        self.status_label.configure(text="Reproduciendo")

    def pause_song(self) -> None:
        if self.playback_active and not self.paused:
            self.elapsed_before_pause = self._current_elapsed()
            pygame.mixer.music.pause()
            self.paused = True
            self.status_label.configure(text="En pausa")

    def stop_song(self) -> None:
        if pygame is not None and pygame.mixer.get_init():
            pygame.mixer.music.stop()
        self.playback_active = False
        self.paused = False
        self.play_started_at = None
        self.elapsed_before_pause = 0.0
        if self.current_index is not None and self.current_index < len(self.song_paths):
            self.time_label.configure(
                text=f"00:00 / {self._format_time(self.current_duration)}"
            )
        else:
            self.time_label.configure(text="00:00 / 00:00")
        self.status_label.configure(text="Detenido")

    def previous_song(self) -> None:
        if not self.song_paths:
            return
        index = self._selected_index()
        if index is None:
            index = 0
        else:
            index = (index - 1) % len(self.song_paths)
        self._select_and_play(index)

    def next_song(self) -> None:
        if not self.song_paths:
            return
        index = self._selected_index()
        if index is None:
            index = -1
        index = (index + 1) % len(self.song_paths)
        self._select_and_play(index)

    def _select_and_play(self, index: int) -> None:
        self.song_list.selection_clear(0, tk.END)
        self.song_list.selection_set(index)
        self.song_list.activate(index)
        self.song_list.see(index)
        self.current_index = index
        self.current_duration = self._read_duration(self.song_paths[index])
        self.title_label.configure(text=os.path.basename(self.song_paths[index]))
        self.play_song()

    def set_volume(self, value: str) -> None:
        if pygame is not None and pygame.mixer.get_init():
            pygame.mixer.music.set_volume(max(0.0, min(1.0, float(value) / 100.0)))

    def _current_elapsed(self) -> float:
        if self.paused:
            return self.elapsed_before_pause
        if self.play_started_at is None:
            return self.elapsed_before_pause
        return self.elapsed_before_pause + (time.monotonic() - self.play_started_at)

    def _tick(self) -> None:
        if self.closing:
            return
        if self.playback_active and not self.paused:
            if pygame.mixer.music.get_busy():
                elapsed = self._current_elapsed()
                if self.current_duration > 0:
                    elapsed = min(elapsed, self.current_duration)
                self.time_label.configure(
                    text=f"{self._format_time(elapsed)} / {self._format_time(self.current_duration)}"
                )
            else:
                # La pista terminó de forma natural: avanza a la siguiente.
                self.playback_active = False
                self.next_song()
        self.root.after(400, self._tick)

    def close(self) -> None:
        self.closing = True
        if pygame is not None:
            try:
                pygame.mixer.music.stop()
                pygame.mixer.quit()
            except pygame.error:
                pass
        self.root.destroy()


def launch_player() -> None:
    """Punto de entrada público para abrir el reproductor desde music_manager.py."""
    root = tk.Tk()
    try:
        MusicPlayerApp(root)
    except RuntimeError as exc:
        root.withdraw()
        messagebox.showerror("No se puede iniciar el reproductor", str(exc))
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    launch_player()
