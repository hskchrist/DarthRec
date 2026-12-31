# DarthRec para Windows

Grabador de pantalla. Un solo archivo: `DarthRec.exe`, se abre con doble clic
y no necesita instalar nada.

## Qué hace
- Graba la pantalla a la resolución y los Hz de tu monitor, con fotogramas parejos.
- Usa el codificador de tu tarjeta de video (NVIDIA, AMD o Intel) para que grabar
  no te baje los fps del juego. Si no hay ninguno, usa el procesador.
- Graba el sonido del PC sin necesitar "Stereo Mix" ni programas extra.
- Micrófono aparte, se puede mezclar con el sonido del PC.
- Tu cámara en una esquina del video, con tamaño y esquina a elección.
- Modo de **solo audio**, que guarda un .m4a.
- Los videos quedan en `Vídeos\DarthRec`.

## Compilar desde el código
No hace falta: el programa se compila solo en GitHub (pestaña Actions).
Si lo quieres hacer a mano en Windows:

    pip install pyinstaller pillow -r requirements.txt
    # deja un ffmpeg.exe en esta misma carpeta
    python icono.py
    pyinstaller --onefile --windowed --name DarthRec --icon darthrec.ico ^
        --add-binary "ffmpeg.exe;." --hidden-import pyaudiowpatch darthrec.py
