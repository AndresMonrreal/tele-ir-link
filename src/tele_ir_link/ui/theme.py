"""Colores, fuentes y ajustes de pantalla de la interfaz."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont

PAPEL = "#FFFFFF"
PANEL = "#F5F6F7"
TINTA = "#16191D"
TINTA2 = "#58616C"
REGLA = "#D5DAE0"
REGLA_SUAVE = "#ECEEF1"
DATOS = "#2447B8"
DATOS_SUAVE = "#E7ECF9"
ACK = "#17714F"
ACK_SUAVE = "#E4F1EB"
ERROR = "#BE2F1E"
ERROR_SUAVE = "#FAE7E4"
PERDIDA = "#8B939D"
RESALTADOR = "#FFE45C"
AMBAR = "#B26A00"            # tercera serie de las gráficas

# Osciloscopio
OSC_FONDO = "#0F1922"
OSC_REJILLA = "#243642"
OSC_TEXTO = "#E9EEF2"
OSC_TENUE = "#93A7B6"
OSC_ENVIA = "#55C8F0"
OSC_CANAL = "#FFE45C"
OSC_RECIBE = "#62D6A0"
OSC_ERROR = "#FF7060"
OSC_RAFAGA = "#3B2129"

ANCHO_VENTANA = 1440
ALTO_VENTANA = 960
ALTO_ENCABEZADO = 56
ANCHO_COLUMNA = 280
X_PRINCIPAL = 304


def activar_dpi_awareness() -> None:
    """Evita que Windows escale (y desenfoque) la ventana. Llamar antes de crear Tk."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # por monitor
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def area_util(root: tk.Misc) -> tuple[tuple[int, int, int, int], tuple[int, int]]:
    """((x, y, ancho, alto) de la pantalla sin la barra de tareas, (ancho, alto) que el marco
    de Windows suma a la ventana: título y bordes)."""
    if sys.platform == "win32":
        try:
            from ctypes import wintypes
            area, marco = wintypes.RECT(), wintypes.RECT()
            u = ctypes.windll.user32
            if u.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0) and                     u.AdjustWindowRectExForDpi(ctypes.byref(marco), 0x00CF0000, False, 0,
                                               u.GetDpiForSystem()):
                return ((area.left, area.top, area.right - area.left, area.bottom - area.top),
                        (marco.right - marco.left, marco.bottom - marco.top))
        except (AttributeError, OSError):
            pass
    return (0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 40), (0, 40)


def geometria_ventana(area: tuple[int, int, int, int], marco: tuple[int, int]) -> str:
    """1440x960 centrada en el área útil; si no cabe con su marco, se reduce. Así la barra de
    tareas nunca tapa la parte de abajo."""
    x0, y0, ancho_area, alto_area = area
    ancho = min(ANCHO_VENTANA, ancho_area)
    alto = min(ALTO_VENTANA, alto_area - marco[1])
    x = x0 + max((ancho_area - ancho - marco[0]) // 2, 0)
    y = y0 + max((alto_area - alto - marco[1]) // 2, 0)
    return f"{ancho}x{alto}+{x}+{y}"


@dataclass
class Fuentes:
    marca: tkfont.Font
    titulo: tkfont.Font
    cuerpo: tkfont.Font
    cuerpo_medio: tkfont.Font
    etiqueta: tkfont.Font
    etiqueta_medio: tkfont.Font
    dato: tkfont.Font
    cifra: tkfont.Font


def _primera(disponibles: set[str], candidatas: list[str]) -> str | None:
    return next((c for c in candidatas if c in disponibles), None)


def crear_fuentes(root: tk.Misc) -> Fuentes:
    """IBM Plex si está instalada; si no, Segoe UI y Consolas. Tamaños en px (negativos)."""
    disp = set(tkfont.families(root))
    sans = _primera(disp, ["IBM Plex Sans", "Segoe UI"]) or "TkDefaultFont"
    medio = _primera(disp, ["IBM Plex Sans Medium", "Segoe UI Semibold"])
    semi = _primera(disp, ["IBM Plex Sans SemiBold", "Segoe UI Semibold"])
    mono = _primera(disp, ["IBM Plex Mono", "Consolas"]) or "TkFixedFont"

    def f(familia: str | None, px: int, negrita: bool = False) -> tkfont.Font:
        return tkfont.Font(root=root, family=familia or sans, size=-px,
                           weight="bold" if negrita else "normal")

    return Fuentes(
        marca=f(semi, 20, semi is None), titulo=f(semi, 15, semi is None),
        cuerpo=f(sans, 13), cuerpo_medio=f(medio, 13, medio is None),
        etiqueta=f(sans, 12), etiqueta_medio=f(medio, 12, medio is None),
        dato=f(mono, 12), cifra=f(mono, 22),
    )


def configurar_ttk(root: tk.Misc, fuentes: Fuentes) -> None:
    """Estilo plano para los combobox y spinbox (sin sombras ni relieve)."""
    from tkinter import ttk

    estilo = ttk.Style(root)
    estilo.theme_use("clam")
    for nombre in ("TCombobox", "TSpinbox"):
        estilo.configure(nombre, fieldbackground=PANEL, background=PANEL, foreground=TINTA,
                         bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL,
                         arrowcolor=TINTA2, arrowsize=12, padding=(0, 2), relief="flat")
        estilo.map(nombre, fieldbackground=[("readonly", PANEL), ("focus", PANEL)],
                   bordercolor=[("focus", TINTA2)], foreground=[("disabled", TINTA2)])
    for orientacion in ("Vertical", "Horizontal"):
        nombre = f"Pagina.{orientacion}.TScrollbar"
        estilo.configure(nombre, background=PERDIDA, troughcolor=REGLA_SUAVE,
                         bordercolor=REGLA, lightcolor=PERDIDA, darkcolor=PERDIDA,
                         arrowcolor=TINTA, arrowsize=16, gripcount=0)
        estilo.map(nombre, background=[("pressed", TINTA), ("active", TINTA2)])
    root.option_add("*TCombobox*Listbox.font", fuentes.cuerpo)
    root.option_add("*TCombobox*Listbox.background", PAPEL)
    root.option_add("*TCombobox*Listbox.foreground", TINTA)
    root.option_add("*TCombobox*Listbox.selectBackground", DATOS_SUAVE)
    root.option_add("*TCombobox*Listbox.selectForeground", TINTA)
