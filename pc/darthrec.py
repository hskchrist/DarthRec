"""DarthRec para Windows - grabador de pantalla. Ventana principal."""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog

from nucleo import (
    Ajustes, Grabacion, SIN_VENTANA, detectar, info_pantalla, bitrate_para,
)

FONDO = "#0c0c0e"
PANEL = "#17171b"
BORDE = "#26262c"
TEXTO = "#f2f2f4"
SUAVE = "#8b8b96"
ROJO = "#e11d2e"
ROJO_OSCURO = "#8f1420"
VERDE = "#2ecc71"

F_TITULO = ("Segoe UI Semibold", 22)
F_NORMAL = ("Segoe UI", 10)
F_CHICO = ("Segoe UI", 9)
F_BOTON = ("Segoe UI Semibold", 13)


class Chips(tk.Frame):
    """Fila de opciones donde solo una queda marcada."""

    def __init__(self, padre, opciones, valor, al_cambiar):
        super().__init__(padre, bg=FONDO)
        self.al_cambiar = al_cambiar
        self.valor = valor
        self.botones = {}
        for v, etiqueta in opciones:
            b = tk.Label(
                self, text=etiqueta, font=F_CHICO, padx=14, pady=6,
                cursor="hand2", bd=0,
            )
            b.pack(side="left", padx=(0, 6))
            b.bind("<Button-1>", lambda _e, vv=v: self._tocar(vv))
            self.botones[v] = b
        self._pintar()

    def _tocar(self, v):
        if self.valor == v:
            return
        self.valor = v
        self._pintar()
        self.al_cambiar(v)

    def _pintar(self):
        for v, b in self.botones.items():
            activo = (v == self.valor)
            b.configure(
                bg=ROJO if activo else PANEL,
                fg="#ffffff" if activo else SUAVE,
            )

    def habilitar(self, si):
        for b in self.botones.values():
            b.configure(cursor="hand2" if si else "arrow")
        self._activo = si


class Casilla(tk.Frame):
    def __init__(self, padre, texto, valor, al_cambiar):
        super().__init__(padre, bg=FONDO)
        self.var = tk.BooleanVar(value=valor)
        self.al_cambiar = al_cambiar
        self.caja = tk.Label(self, width=2, font=F_CHICO, cursor="hand2")
        self.caja.pack(side="left")
        self.rotulo = tk.Label(self, text=texto, font=F_NORMAL, bg=FONDO, fg=TEXTO, cursor="hand2")
        self.rotulo.pack(side="left", padx=(8, 0))
        for w in (self.caja, self.rotulo):
            w.bind("<Button-1>", lambda _e: self.alternar())
        self._pintar()

    def alternar(self):
        self.var.set(not self.var.get())
        self._pintar()
        self.al_cambiar(self.var.get())

    def _pintar(self):
        on = self.var.get()
        self.caja.configure(text="✓" if on else " ", bg=ROJO if on else PANEL, fg="#ffffff")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DarthRec")
        self.configure(bg=FONDO)
        self.geometry("520x720")
        self.minsize(480, 640)
        self.resizable(False, True)

        self.a = Ajustes()
        self.a.carpeta = os.path.join(os.path.expanduser("~"), "Videos", "DarthRec")
        self.pantalla = info_pantalla()
        self.cap = None
        self.grabacion = None
        self.reloj = None
        # Los hilos de fondo no tocan la ventana: dejan el recado aqui y la
        # ventana lo recoge desde su propio hilo.
        self.cola = queue.Queue()
        self.vivo = True

        self._armar()
        self._bombear()
        threading.Thread(target=self._detectar, daemon=True).start()

    def _bombear(self):
        if not self.vivo:
            return
        while True:
            try:
                tarea = self.cola.get_nowait()
            except queue.Empty:
                break
            try:
                tarea()
            except Exception:
                pass
        self.after(100, self._bombear)

    def _recado(self, tarea):
        self.cola.put(tarea)

    # ------------------------------------------------------------ interfaz
    def _titulo_seccion(self, texto):
        tk.Label(self.cuerpo, text=texto.upper(), font=("Segoe UI Semibold", 8),
                 bg=FONDO, fg=SUAVE).pack(anchor="w", pady=(16, 6))

    def _armar(self):
        cab = tk.Frame(self, bg=FONDO)
        cab.pack(fill="x", padx=24, pady=(20, 0))
        tk.Label(cab, text="DarthRec", font=F_TITULO, bg=FONDO, fg=TEXTO).pack(anchor="w")
        self.lbl_equipo = tk.Label(cab, text="Revisando tu equipo…", font=F_CHICO,
                                   bg=FONDO, fg=SUAVE, justify="left")
        self.lbl_equipo.pack(anchor="w", pady=(2, 0))

        self.cuerpo = tk.Frame(self, bg=FONDO)
        self.cuerpo.pack(fill="both", expand=True, padx=24)

        self._titulo_seccion("Qué grabar")
        self.chips_modo = Chips(
            self.cuerpo,
            [(False, "🖥  Pantalla"), (True, "🎧  Solo audio")],
            self.a.solo_audio, self._cambiar_modo,
        )
        self.chips_modo.pack(anchor="w")

        self.caja_video = tk.Frame(self.cuerpo, bg=FONDO)
        self.caja_video.pack(fill="x")

        tk.Label(self.caja_video, text="CALIDAD", font=("Segoe UI Semibold", 8),
                 bg=FONDO, fg=SUAVE).pack(anchor="w", pady=(16, 6))
        self.chips_calidad = Chips(
            self.caja_video,
            [("Maxima", "Máxima"), ("Alta", "Alta"), ("Ahorro", "Ahorro")],
            self.a.calidad, self._cambiar_calidad,
        )
        self.chips_calidad.pack(anchor="w")

        tk.Label(self.caja_video, text="FLUIDEZ", font=("Segoe UI Semibold", 8),
                 bg=FONDO, fg=SUAVE).pack(anchor="w", pady=(16, 6))
        self.chips_fps = Chips(
            self.caja_video,
            [(0, "Auto"), (60, "60 fps"), (30, "30 fps")],
            self.a.fps, self._cambiar_fps,
        )
        self.chips_fps.pack(anchor="w")
        self.lbl_plan = tk.Label(self.caja_video, text="", font=F_CHICO, bg=FONDO, fg=SUAVE)
        self.lbl_plan.pack(anchor="w", pady=(6, 0))

        self._titulo_seccion("Sonido")
        self.c_pc = Casilla(self.cuerpo, "Sonido del PC (juego, música, videos)",
                            self.a.audio_pc, self._cambiar_pc)
        self.c_pc.pack(anchor="w", pady=2)
        self.c_mic = Casilla(self.cuerpo, "Micrófono", self.a.microfono, self._cambiar_mic)
        self.c_mic.pack(anchor="w", pady=2)
        self.combo_mic = tk.StringVar()
        self.menu_mic = tk.OptionMenu(self.cuerpo, self.combo_mic, "")
        self._estilo_menu(self.menu_mic)

        self.caja_cam = tk.Frame(self.cuerpo, bg=FONDO)
        self.caja_cam.pack(fill="x")
        tk.Label(self.caja_cam, text="CÁMARA", font=("Segoe UI Semibold", 8),
                 bg=FONDO, fg=SUAVE).pack(anchor="w", pady=(16, 6))
        self.c_cam = Casilla(self.caja_cam, "Mostrar mi cámara sobre el video",
                             self.a.camara, self._cambiar_cam)
        self.c_cam.pack(anchor="w", pady=2)
        self.combo_cam = tk.StringVar()
        self.menu_cam = tk.OptionMenu(self.caja_cam, self.combo_cam, "")
        self._estilo_menu(self.menu_cam)
        self.caja_cam_extra = tk.Frame(self.caja_cam, bg=FONDO)
        self.chips_esquina = Chips(
            self.caja_cam_extra,
            [("abajo derecha", "↘"), ("abajo izquierda", "↙"),
             ("arriba derecha", "↗"), ("arriba izquierda", "↖")],
            self.a.cam_esquina, self._cambiar_esquina,
        )
        self.chips_esquina.pack(side="left")
        self.chips_tam = Chips(
            self.caja_cam_extra,
            [(180, "Chica"), (240, "Media"), (340, "Grande")],
            self.a.cam_alto, self._cambiar_tam,
        )
        self.chips_tam.pack(side="left", padx=(12, 0))

        self._titulo_seccion("Dónde se guarda")
        fila = tk.Frame(self.cuerpo, bg=PANEL, highlightbackground=BORDE, highlightthickness=1)
        fila.pack(fill="x")
        self.lbl_carpeta = tk.Label(fila, text=self.a.carpeta, font=F_CHICO, bg=PANEL,
                                    fg=SUAVE, anchor="w", padx=10, pady=8)
        self.lbl_carpeta.pack(side="left", fill="x", expand=True)
        tk.Label(fila, text="Cambiar", font=F_CHICO, bg=PANEL, fg=ROJO, padx=10,
                 cursor="hand2").pack(side="right")
        fila.winfo_children()[-1].bind("<Button-1>", lambda _e: self._elegir_carpeta())

        pie = tk.Frame(self, bg=FONDO)
        pie.pack(fill="x", side="bottom", padx=24, pady=20)
        self.lbl_estado = tk.Label(pie, text="", font=F_CHICO, bg=FONDO, fg=SUAVE,
                                   wraplength=460, justify="left")
        self.lbl_estado.pack(anchor="w", pady=(0, 10))
        self.boton = tk.Label(pie, text="DETECTANDO…", font=F_BOTON, bg=ROJO_OSCURO,
                              fg="#ffffff", pady=14, cursor="watch")
        self.boton.pack(fill="x")
        self.boton.bind("<Button-1>", lambda _e: self._tocar_boton())

        self._refrescar_visibilidad()

    def _estilo_menu(self, menu):
        menu.configure(bg=PANEL, fg=TEXTO, font=F_CHICO, bd=0, highlightthickness=1,
                       highlightbackground=BORDE, activebackground=ROJO,
                       activeforeground="#ffffff", anchor="w")
        menu["menu"].configure(bg=PANEL, fg=TEXTO, font=F_CHICO,
                               activebackground=ROJO, activeforeground="#ffffff", bd=0)

    def _llenar_menu(self, menu, var, opciones, al_elegir):
        m = menu["menu"]
        m.delete(0, "end")
        if not opciones:
            var.set("No se encontró ninguno")
            return
        for o in opciones:
            m.add_command(label=o, command=lambda v=o: (var.set(v), al_elegir(v)))
        if var.get() not in opciones:
            var.set(opciones[0])
            al_elegir(opciones[0])

    # ------------------------------------------------------------ deteccion
    def _detectar(self):
        cap = detectar()
        self._recado(lambda: self._mostrar_equipo(cap))

    def _mostrar_equipo(self, cap):
        self.cap = cap
        p = self.pantalla
        captura = "Desktop Duplication" if cap.ddagrab else "captura básica (GDI)"
        self.lbl_equipo.configure(
            text="%d × %d a %d Hz  ·  %s  ·  %s" % (p.ancho, p.alto, p.hz, cap.etiqueta, captura)
        )
        self._llenar_menu(self.menu_cam, self.combo_cam, cap.camaras, self._elegir_cam)
        self._llenar_menu(self.menu_mic, self.combo_mic, cap.microfonos, self._elegir_mic)
        if cap.camaras:
            self.a.cam_nombre = cap.camaras[0]
        if cap.microfonos:
            self.a.mic_nombre = cap.microfonos[0]
        if not cap.ddagrab:
            self._estado("Tu ffmpeg no trae Desktop Duplication, así que se usa la captura "
                         "básica: funciona igual pero con menos fluidez.")
        self._actualizar_plan()
        self._listo()

    def _listo(self):
        self.boton.configure(text="● GRABAR", bg=ROJO, cursor="hand2")

    # ------------------------------------------------------------- cambios
    def _cambiar_modo(self, v):
        self.a.solo_audio = v
        self._refrescar_visibilidad()

    def _cambiar_calidad(self, v):
        self.a.calidad = v
        self._actualizar_plan()

    def _cambiar_fps(self, v):
        self.a.fps = v
        self._actualizar_plan()

    def _cambiar_pc(self, v):
        self.a.audio_pc = v

    def _cambiar_mic(self, v):
        self.a.microfono = v
        self._refrescar_visibilidad()

    def _cambiar_cam(self, v):
        self.a.camara = v
        self._refrescar_visibilidad()

    def _cambiar_esquina(self, v):
        self.a.cam_esquina = v

    def _cambiar_tam(self, v):
        self.a.cam_alto = v

    def _elegir_cam(self, v):
        self.a.cam_nombre = v

    def _elegir_mic(self, v):
        self.a.mic_nombre = v

    def _elegir_carpeta(self):
        if self.grabacion:
            return
        d = filedialog.askdirectory(initialdir=self.a.carpeta, title="Dónde guardar los videos")
        if d:
            self.a.carpeta = d
            self.lbl_carpeta.configure(text=d)

    def _refrescar_visibilidad(self):
        if self.a.solo_audio:
            self.caja_video.pack_forget()
            self.caja_cam.pack_forget()
        else:
            self.caja_video.pack(fill="x", after=self.chips_modo)
            self.caja_cam.pack(fill="x")
        if self.a.microfono:
            self.menu_mic.pack(anchor="w", fill="x", pady=(6, 0), after=self.c_mic)
        else:
            self.menu_mic.pack_forget()
        if self.a.camara and not self.a.solo_audio:
            self.menu_cam.pack(anchor="w", fill="x", pady=(6, 0))
            self.caja_cam_extra.pack(anchor="w", pady=(8, 0))
        else:
            self.menu_cam.pack_forget()
            self.caja_cam_extra.pack_forget()

    def _actualizar_plan(self):
        p = self.pantalla
        fps = self.a.fps or p.hz
        br = bitrate_para(p.ancho, p.alto, fps, self.a.calidad)
        self.lbl_plan.configure(
            text="Se grabará a %d × %d, %d fps, %.0f Mbps" % (p.ancho, p.alto, fps, br / 1_000_000)
        )

    def _estado(self, texto, color=SUAVE):
        self.lbl_estado.configure(text=texto, fg=color)

    # ----------------------------------------------------------- grabacion
    def _tocar_boton(self):
        if self.cap is None:
            return
        if self.grabacion:
            self._detener()
        else:
            self._iniciar()

    def _iniciar(self):
        if not self.a.audio_pc and not self.a.microfono and self.a.solo_audio:
            self._estado("Elige al menos una fuente de sonido.", ROJO)
            return
        g = Grabacion(self.cap, self.a, self.pantalla,
                      aviso=lambda t: self._recado(lambda: self._estado(t, ROJO)))
        self._estado("Preparando…")
        self.boton.configure(text="PREPARANDO…", bg=ROJO_OSCURO, cursor="watch")
        self.update_idletasks()
        try:
            g.iniciar()
        except Exception as e:
            self._estado("No se pudo empezar a grabar: %s" % e, ROJO)
            self._listo()
            return
        self.grabacion = g
        self.boton.configure(text="■ DETENER  00:00", bg="#2a2a31", cursor="hand2")
        self._estado("Grabando. Puedes minimizar esta ventana.", VERDE)
        self._tictac()

    def _tictac(self):
        if not self.grabacion:
            return
        s = self.grabacion.segundos()
        self.boton.configure(text="■ DETENER  %02d:%02d:%02d" % (s // 3600, (s // 60) % 60, s % 60)
                             if s >= 3600 else "■ DETENER  %02d:%02d" % (s // 60, s % 60))
        self.reloj = self.after(500, self._tictac)

    def _detener(self):
        g = self.grabacion
        self.grabacion = None
        if self.reloj:
            self.after_cancel(self.reloj)
            self.reloj = None
        self.boton.configure(text="GUARDANDO…", bg=ROJO_OSCURO, cursor="watch")
        self._estado("Cerrando el archivo, no cierres la ventana…")
        self.update_idletasks()

        def trabajo():
            try:
                ruta = g.detener()
                self._recado(lambda: self._guardado(ruta))
            except Exception as e:
                self._recado(lambda: (self._estado("No se pudo guardar: %s" % e, ROJO),
                                      self._listo()))
        threading.Thread(target=trabajo, daemon=True).start()

    def _guardado(self, ruta):
        self._estado("Guardado: %s" % os.path.basename(ruta), VERDE)
        self._listo()
        self.ultima = ruta
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", os.path.normpath(ruta)],
                                 creationflags=SIN_VENTANA)
        except Exception:
            pass

    def destroy(self):
        self.vivo = False
        if self.grabacion:
            try:
                self.grabacion.detener()
            except Exception:
                pass
        super().destroy()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
