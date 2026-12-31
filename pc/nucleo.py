"""
DarthRec PC - nucleo de grabacion.
Captura la pantalla por Desktop Duplication (lo mas fluido que da Windows),
el sonido del PC por WASAPI loopback y, si se pide, el microfono y la camara.
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
import wave
from dataclasses import dataclass, field

SIN_VENTANA = 0x08000000 if os.name == "nt" else 0

CALIDADES = {
    "Maxima": 0.18,
    "Alta": 0.11,
    "Ahorro": 0.06,
}
TECHO_BITRATE = 50_000_000
PISO_BITRATE = 3_000_000


def ruta_recurso(nombre: str) -> str:
    """Encuentra un archivo junto al programa, tambien cuando va dentro del .exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    directo = os.path.join(base, nombre)
    if os.path.exists(directo):
        return directo
    return nombre


def ffmpeg_bin() -> str:
    return ruta_recurso("ffmpeg.exe" if os.name == "nt" else "ffmpeg")


def _correr(cmd, tiempo=25):
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=tiempo,
            creationflags=SIN_VENTANA, errors="replace",
        )
        return (p.stdout or "") + (p.stderr or ""), p.returncode
    except Exception as e:
        return str(e), 1


# ---------------------------------------------------------------- pantalla

@dataclass
class Pantalla:
    ancho: int = 1920
    alto: int = 1080
    hz: int = 60


def info_pantalla() -> Pantalla:
    """Resolucion real y tasa de refresco del monitor principal."""
    if os.name != "nt":
        return Pantalla()
    try:
        u32 = ctypes.windll.user32
        u32.SetProcessDPIAware()
        ancho = u32.GetSystemMetrics(0)
        alto = u32.GetSystemMetrics(1)

        class DEVMODE(ctypes.Structure):
            _fields_ = [
                ("dmDeviceName", ctypes.c_wchar * 32),
                ("dmSpecVersion", ctypes.c_ushort),
                ("dmDriverVersion", ctypes.c_ushort),
                ("dmSize", ctypes.c_ushort),
                ("dmDriverExtra", ctypes.c_ushort),
                ("dmFields", ctypes.c_ulong),
                ("dmPositionX", ctypes.c_long),
                ("dmPositionY", ctypes.c_long),
                ("dmDisplayOrientation", ctypes.c_ulong),
                ("dmDisplayFixedOutput", ctypes.c_ulong),
                ("dmColor", ctypes.c_short),
                ("dmDuplex", ctypes.c_short),
                ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short),
                ("dmCollate", ctypes.c_short),
                ("dmFormName", ctypes.c_wchar * 32),
                ("dmLogPixels", ctypes.c_ushort),
                ("dmBitsPerPel", ctypes.c_ulong),
                ("dmPelsWidth", ctypes.c_ulong),
                ("dmPelsHeight", ctypes.c_ulong),
                ("dmDisplayFlags", ctypes.c_ulong),
                ("dmDisplayFrequency", ctypes.c_ulong),
                ("dmICMMethod", ctypes.c_ulong),
                ("dmICMIntent", ctypes.c_ulong),
                ("dmMediaType", ctypes.c_ulong),
                ("dmDitherType", ctypes.c_ulong),
                ("dmReserved1", ctypes.c_ulong),
                ("dmReserved2", ctypes.c_ulong),
                ("dmPanningWidth", ctypes.c_ulong),
                ("dmPanningHeight", ctypes.c_ulong),
            ]

        dm = DEVMODE()
        dm.dmSize = ctypes.sizeof(DEVMODE)
        hz = 60
        if u32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
            if dm.dmPelsWidth:
                ancho, alto = int(dm.dmPelsWidth), int(dm.dmPelsHeight)
            if dm.dmDisplayFrequency > 1:
                hz = int(dm.dmDisplayFrequency)
        return Pantalla(ancho, alto, max(24, min(hz, 240)))
    except Exception:
        return Pantalla()


# ---------------------------------------------------------- capacidades

@dataclass
class Capacidades:
    codificador: str = "libx264"
    etiqueta: str = "CPU"
    ddagrab: bool = False
    camaras: list = field(default_factory=list)
    microfonos: list = field(default_factory=list)


def _tiene_ddagrab(ff: str) -> bool:
    salida, _ = _correr([ff, "-hide_banner", "-filters"])
    return "ddagrab" in salida


def _probar_codificador(ff: str, enc: str) -> bool:
    """Lo prueba de verdad con un video de juguete; estar en la lista no basta."""
    cmd = [
        ff, "-hide_banner", "-v", "error",
        "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=0.3",
        "-c:v", enc, "-f", "null", "-",
    ]
    _, codigo = _correr(cmd, tiempo=40)
    return codigo == 0


def _dispositivos(ff: str):
    salida, _ = _correr([ff, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"])
    camaras, micros, seccion = [], [], None
    for linea in salida.splitlines():
        bajo = linea.lower()
        if "directshow video devices" in bajo:
            seccion = "v"
            continue
        if "directshow audio devices" in bajo:
            seccion = "a"
            continue
        if '"' not in linea or "alternative name" in bajo:
            continue
        nombre = linea.split('"')[1]
        if seccion == "v" and nombre not in camaras:
            camaras.append(nombre)
        elif seccion == "a" and nombre not in micros:
            micros.append(nombre)
    return camaras, micros


def detectar(ff: str = None) -> Capacidades:
    ff = ff or ffmpeg_bin()
    cap = Capacidades()
    cap.ddagrab = _tiene_ddagrab(ff)
    for enc, etiqueta in [
        ("h264_nvenc", "NVIDIA"),
        ("h264_amf", "AMD"),
        ("h264_qsv", "Intel"),
    ]:
        if _probar_codificador(ff, enc):
            cap.codificador, cap.etiqueta = enc, etiqueta
            break
    try:
        cap.camaras, cap.microfonos = _dispositivos(ff)
    except Exception:
        pass
    return cap


def bitrate_para(ancho: int, alto: int, fps: int, calidad: str) -> int:
    bpp = CALIDADES.get(calidad, CALIDADES["Alta"])
    br = int(ancho * alto * fps * bpp)
    return max(PISO_BITRATE, min(br, TECHO_BITRATE))


def opciones_codificador(enc: str, bitrate: int, fps: int):
    g = str(max(2, fps * 2))
    if enc == "h264_nvenc":
        return [
            "-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq",
            "-rc", "vbr", "-b:v", str(bitrate), "-maxrate", str(int(bitrate * 1.5)),
            "-bufsize", str(bitrate * 2), "-g", g, "-bf", "0",
        ]
    if enc == "h264_amf":
        return [
            "-c:v", "h264_amf", "-quality", "balanced", "-rc", "vbr_latency",
            "-b:v", str(bitrate), "-maxrate", str(int(bitrate * 1.5)), "-g", g,
        ]
    if enc == "h264_qsv":
        return [
            "-c:v", "h264_qsv", "-preset", "medium",
            "-b:v", str(bitrate), "-maxrate", str(int(bitrate * 1.5)), "-g", g,
        ]
    return [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-maxrate", str(bitrate), "-bufsize", str(bitrate * 2), "-g", g,
    ]


# ------------------------------------------------------------------ audio

class AudioPC(threading.Thread):
    """Graba a un .wav lo que suena por los parlantes, sin necesitar Stereo Mix."""

    def __init__(self, destino: str):
        super().__init__(daemon=True)
        self.destino = destino
        self.corriendo = True
        self.error = None
        self.canales = 2
        self.rate = 48000
        self.listo = threading.Event()

    def run(self):
        try:
            import pyaudiowpatch as pyaudio
        except Exception as e:
            self.error = "No se pudo cargar la captura de audio (%s)" % e
            self.listo.set()
            return
        pa = None
        flujo = None
        wav = None
        try:
            pa = pyaudio.PyAudio()
            try:
                wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                salida = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
            except Exception:
                salida = pa.get_default_output_device_info()
            loop = None
            if not salida.get("isLoopbackDevice", False):
                for d in pa.get_loopback_device_info_generator():
                    if salida["name"] in d["name"]:
                        loop = d
                        break
            loop = loop or salida
            self.canales = int(loop.get("maxInputChannels") or 2) or 2
            self.rate = int(loop.get("defaultSampleRate") or 48000)
            trozo = max(256, int(self.rate / 50))
            wav = wave.open(self.destino, "wb")
            wav.setnchannels(self.canales)
            wav.setsampwidth(2)
            wav.setframerate(self.rate)
            flujo = pa.open(
                format=pyaudio.paInt16, channels=self.canales, rate=self.rate,
                input=True, input_device_index=int(loop["index"]),
                frames_per_buffer=trozo,
            )
            self.listo.set()
            while self.corriendo:
                wav.writeframes(flujo.read(trozo, exception_on_overflow=False))
        except Exception as e:
            self.error = str(e)
        finally:
            self.listo.set()
            for cerrar in (
                lambda: flujo.stop_stream(), lambda: flujo.close(),
                lambda: wav.close(), lambda: pa.terminate(),
            ):
                try:
                    cerrar()
                except Exception:
                    pass

    def detener(self):
        self.corriendo = False
        self.join(5)


# ------------------------------------------------------------- grabacion

@dataclass
class Ajustes:
    solo_audio: bool = False
    fps: int = 0           # 0 = los Hz del monitor
    calidad: str = "Maxima"
    audio_pc: bool = True
    microfono: bool = False
    mic_nombre: str = ""
    camara: bool = False
    cam_nombre: str = ""
    cam_alto: int = 240
    cam_esquina: str = "abajo derecha"
    carpeta: str = ""


class Grabacion:
    def __init__(self, cap: Capacidades, ajustes: Ajustes, pantalla: Pantalla, aviso=None):
        self.cap = cap
        self.a = ajustes
        self.p = pantalla
        self.aviso = aviso or (lambda t: None)
        self.proc = None
        self.audio = None
        self.wav_pc = None
        self.wav_mic = None
        self.salida = None
        self.temp = None
        self.inicio = 0.0

    # --------- armado del comando
    def _filtro_camara(self, idx_cam, etiqueta_pantalla):
        pos = {
            "abajo derecha": "W-w-24:H-h-24",
            "abajo izquierda": "24:H-h-24",
            "arriba derecha": "W-w-24:24",
            "arriba izquierda": "24:24",
        }.get(self.a.cam_esquina, "W-w-24:H-h-24")
        return (
            "[%d:v]scale=-2:%d,setsar=1[cam];"
            "%s[cam]overlay=%s:shortest=0[v]" % (idx_cam, self.a.cam_alto, etiqueta_pantalla, pos)
        )

    def _comando_video(self, destino):
        ff = ffmpeg_bin()
        fps = self.a.fps or self.p.hz
        cmd = [ff, "-hide_banner", "-y", "-loglevel", "warning"]
        entradas = []
        idx = 0

        usa_dda = self.cap.ddagrab
        if not usa_dda:
            cmd += ["-f", "gdigrab", "-framerate", str(fps), "-i", "desktop"]
            idx_pantalla = idx
            idx += 1
        else:
            idx_pantalla = None

        idx_cam = None
        if self.a.camara and self.a.cam_nombre:
            cmd += ["-f", "dshow", "-rtbufsize", "256M", "-i", "video=%s" % self.a.cam_nombre]
            idx_cam = idx
            idx += 1

        idx_mic = None
        if self.a.microfono and self.a.mic_nombre:
            cmd += ["-f", "dshow", "-rtbufsize", "128M", "-i", "audio=%s" % self.a.mic_nombre]
            idx_mic = idx
            idx += 1

        if usa_dda:
            fuente = "ddagrab=output_idx=0:framerate=%d,hwdownload,format=bgra" % fps
            if idx_cam is None:
                grafo = "%s,format=yuv420p[v]" % fuente
            else:
                grafo = "%s[scr];%s" % (fuente, self._filtro_camara(idx_cam, "[scr]"))
                grafo += ";[v]format=yuv420p[vout]"
        else:
            if idx_cam is None:
                grafo = "[%d:v]format=yuv420p[v]" % idx_pantalla
            else:
                grafo = self._filtro_camara(idx_cam, "[%d:v]" % idx_pantalla)
                grafo += ";[v]format=yuv420p[vout]"

        etiqueta = "[vout]" if (idx_cam is not None) else "[v]"
        cmd += ["-filter_complex", grafo, "-map", etiqueta]
        if idx_mic is not None:
            cmd += ["-map", "%d:a" % idx_mic, "-c:a", "aac", "-b:a", "256k", "-ar", "48000"]

        br = bitrate_para(self.p.ancho, self.p.alto, fps, self.a.calidad)
        cmd += opciones_codificador(self.cap.codificador, br, fps)
        cmd += ["-fps_mode", "cfr", "-r", str(fps), destino]
        return cmd

    # --------- ciclo de vida
    def iniciar(self):
        carpeta = self.a.carpeta or os.path.join(os.path.expanduser("~"), "Videos", "DarthRec")
        os.makedirs(carpeta, exist_ok=True)
        marca = time.strftime("%Y-%m-%d_%H-%M-%S")
        ext = "m4a" if self.a.solo_audio else "mp4"
        self.salida = os.path.join(carpeta, "DarthRec_%s.%s" % (marca, ext))
        self.temp = os.path.join(carpeta, ".tmp_%s.mp4" % marca)

        if self.a.audio_pc:
            self.wav_pc = os.path.join(carpeta, ".tmp_%s.wav" % marca)
            self.audio = AudioPC(self.wav_pc)
            self.audio.start()
            self.audio.listo.wait(6)
            if self.audio.error:
                self.aviso("Sin sonido del PC: %s" % self.audio.error)
                self.wav_pc = None
                self.audio = None

        if self.a.solo_audio:
            if self.a.microfono and self.a.mic_nombre:
                self.wav_mic = os.path.join(carpeta, ".tmp_%s_mic.wav" % marca)
                cmd = [
                    ffmpeg_bin(), "-hide_banner", "-y", "-loglevel", "warning",
                    "-f", "dshow", "-rtbufsize", "128M",
                    "-i", "audio=%s" % self.a.mic_nombre,
                    "-c:a", "pcm_s16le", "-ar", "48000", self.wav_mic,
                ]
                self.proc = subprocess.Popen(
                    cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE, creationflags=SIN_VENTANA,
                )
                time.sleep(1.0)
                if self.proc.poll() is not None:
                    self.proc = None
                    self.wav_mic = None
                    self.aviso("No se pudo abrir el microfono")
        else:
            cmd = self._comando_video(self.temp)
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, creationflags=SIN_VENTANA,
            )
            time.sleep(1.2)
            if self.proc.poll() is not None:
                err = (self.proc.stderr.read() or b"").decode("utf-8", "replace")
                self.detener_audio()
                raise RuntimeError(err.strip()[-600:] or "ffmpeg no pudo iniciar")
        self.inicio = time.time()

    def detener_audio(self):
        if self.audio:
            self.audio.detener()
            self.audio = None

    def segundos(self):
        return int(time.time() - self.inicio) if self.inicio else 0

    def detener(self):
        """Cierra limpio y deja el archivo final armado."""
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(b"q")
                self.proc.stdin.flush()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=20)
            except Exception:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=10)
                except Exception:
                    self.proc.kill()
        self.detener_audio()
        try:
            return self._armar_final()
        finally:
            for t in (self.temp, self.wav_pc, self.wav_mic):
                if t and os.path.exists(t):
                    try:
                        os.remove(t)
                    except Exception:
                        pass

    def _armar_final(self):
        ff = ffmpeg_bin()
        hay_video = (not self.a.solo_audio) and self.temp and os.path.exists(self.temp) \
            and os.path.getsize(self.temp) > 1024
        hay_pc = self.wav_pc and os.path.exists(self.wav_pc) and os.path.getsize(self.wav_pc) > 1024

        hay_mic = self.wav_mic and os.path.exists(self.wav_mic) \
            and os.path.getsize(self.wav_mic) > 1024

        if self.a.solo_audio:
            if not hay_pc and not hay_mic:
                raise RuntimeError("No se grabo nada de audio")
            cmd = [ff, "-hide_banner", "-y", "-loglevel", "error"]
            if hay_pc:
                cmd += ["-i", self.wav_pc]
            if hay_mic:
                cmd += ["-i", self.wav_mic]
            if hay_pc and hay_mic:
                cmd += [
                    "-filter_complex",
                    "[0:a][1:a]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[a]",
                    "-map", "[a]",
                ]
            cmd += ["-c:a", "aac", "-b:a", "256k", "-ar", "48000", self.salida]
            _, codigo = _correr(cmd, tiempo=1800)
            if codigo != 0:
                raise RuntimeError("No se pudo guardar el audio")
            return self.salida

        if not hay_video:
            raise RuntimeError("La grabacion de pantalla quedo vacia")

        if not hay_pc:
            os.replace(self.temp, self.salida)
            self.temp = None
            return self.salida

        # Video ya codificado + sonido del PC (+ microfono si ffmpeg lo grabo aparte)
        tiene_mic = self.a.microfono and bool(self.a.mic_nombre)
        cmd = [ff, "-hide_banner", "-y", "-loglevel", "error", "-i", self.temp, "-i", self.wav_pc]
        if tiene_mic:
            cmd += [
                "-filter_complex",
                "[0:a][1:a]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[a]",
                "-map", "0:v", "-map", "[a]",
            ]
        else:
            cmd += ["-map", "0:v", "-map", "1:a"]
        cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                "-movflags", "+faststart", self.salida]
        salida_txt, codigo = _correr(cmd, tiempo=1800)
        if codigo != 0:
            os.replace(self.temp, self.salida)
            self.temp = None
            self.aviso("Se guardo el video, pero sin el sonido del PC")
        return self.salida
