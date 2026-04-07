import threading
import math
import wave
import struct
import os
import io
from collections import deque
from queue import Queue

import numpy as np
import pystray
import sounddevice as sd
import webrtcvad
import winsound
from dotenv import load_dotenv
from groq import Groq
from PIL import Image
from pydub import AudioSegment
from pydub.silence import split_on_silence
# Wir importieren 'keyboard' für den Hotkey und behalten pynput.keyboard für das Tippen
import keyboard as system_keyboard
from pynput import keyboard as pynput_keyboard
import pyperclip
import sys # Importieren, um das Programm beenden zu können

# Lade Umgebungsvariablen aus der .env Datei
load_dotenv()

# --- Globale Zustandsvariablen ---
is_recording = False
is_streaming_mode = True  # True für Live-Modus, False für Manuellen Modus
recording_lock = threading.Lock()
tray_icon = None
typing_queue = Queue()

# --- Konstanten ---
SAMPLE_RATE = 16000
CHUNK_DURATION_MS = 30
CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_DURATION_MS / 1000)
SILENCE_THRESHOLD_S = 0.7  # Zurück auf 0.7s für maximale Stabilität und Pausentoleranz
MIN_SPEECH_SAMPLES = SAMPLE_RATE * 0.5  # Behält den Filter für kurze Geräusche bei

# --- Asset-Erstellung (Töne, Bilder) ---
def play_sound_async(soundfile):
    threading.Thread(target=winsound.PlaySound, args=(soundfile, winsound.SND_FILENAME), daemon=True).start()

def generate_soft_beep(filename, frequency=440, duration_s=0.1, fade_ms=10, volume_percent=60):
    if os.path.exists(filename):
        return
    sample_rate = 44100
    num_samples = int(sample_rate * duration_s)
    fade_samples = int(sample_rate * fade_ms / 1000)
    max_amplitude = int(32767 * (volume_percent / 100.0))
    with wave.open(filename, 'w') as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        for i in range(num_samples):
            if i < fade_samples:
                amplitude = max_amplitude * (i / fade_samples)
            elif i > num_samples - fade_samples:
                amplitude = max_amplitude * ((num_samples - i) / fade_samples)
            else:
                amplitude = max_amplitude
            angle = 2 * math.pi * i * frequency / sample_rate
            value = int(amplitude * math.sin(angle))
            wav_file.writeframes(struct.pack('<h', value))

def create_images():
    grey_image = Image.new('RGB', (64, 64), 'grey')
    red_image = Image.new('RGB', (64, 64), 'red')
    return grey_image, red_image

# --- Transkriptions- und Einfüge-Logik ---
def transcribe_audio(audio_source, filename):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        print("FEHLER: GROQ_API_KEY nicht gesetzt.")
        return None
    try:
        client = Groq(api_key=api_key)
        # PROMPT ENTFERNT: Verhindert, dass die KI bei unklarem Input Teile des Prompts "halluziniert"
        transcription = client.audio.transcriptions.create(
            file=(filename, audio_source.read()),
            model="whisper-large-v3-turbo",
            language="de"
        )
        return transcription.text
    except Exception as e:
        print(f"Fehler bei der Transkription: {e}")
        return None

def pasting_worker():
    controller = pynput_keyboard.Controller()
    while True:
        text_to_paste = typing_queue.get()
        if text_to_paste is None: break
        try:
            original_clipboard = pyperclip.paste()
            pyperclip.copy(text_to_paste)
            threading.Event().wait(0.05)
            with controller.pressed(pynput_keyboard.Key.ctrl):
                controller.press('v')
                controller.release('v')
            threading.Event().wait(0.05)
            pyperclip.copy(original_clipboard)
            if not is_streaming_mode:
                play_sound_async('success.wav')
        except Exception as e:
            print(f"Fehler beim Einfügen: {e}")
        finally:
            typing_queue.task_done()

# --- Modus 1: Live-Streaming (VAD) ---
class VADAudio:
    def __init__(self, aggressiveness=3): # VAD-Aggressivität zurück auf 3 (strengste Stufe)
        self.vad = webrtcvad.Vad(aggressiveness)
        self.audio_queue = deque()
        self.speech_buffer = bytearray()
        self.silent_chunks = 0
        self.is_speaking = False
        self.stream = None

    def audio_callback(self, indata, frames, time, status):
        if status: print(status)
        self.audio_queue.append(indata.tobytes())

    def start(self):
        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype='int16', blocksize=CHUNK_SAMPLES, callback=self.audio_callback)
        self.stream.start()
        while self.stream and self.stream.active:
            self.process_queue()
            sd.sleep(10)

    def stop(self):
        if self.stream:
            self.stream.stop(); self.stream.close(); self.stream = None
            self.process_queue()
            if len(self.speech_buffer) > MIN_SPEECH_SAMPLES * 2:
                self.transcribe_and_queue(self.speech_buffer)
            self.speech_buffer.clear()

    def process_queue(self):
        while len(self.audio_queue) > 0:
            chunk = self.audio_queue.popleft()
            is_speech = self.vad.is_speech(chunk, SAMPLE_RATE)
            if is_speech:
                self.is_speaking = True; self.speech_buffer.extend(chunk); self.silent_chunks = 0
            elif self.is_speaking:
                self.silent_chunks += 1
                num_silent_chunks_needed = int(SILENCE_THRESHOLD_S * 1000 / CHUNK_DURATION_MS)
                if self.silent_chunks > num_silent_chunks_needed:
                    if len(self.speech_buffer) > MIN_SPEECH_SAMPLES * 2:
                        data_to_transcribe = self.speech_buffer[:]
                        threading.Thread(target=self.transcribe_and_queue, args=(data_to_transcribe,)).start()
                    self.is_speaking = False; self.speech_buffer.clear(); self.silent_chunks = 0
                else:
                    self.speech_buffer.extend(chunk)

    def transcribe_and_queue(self, audio_data):
        wav_io = io.BytesIO()
        with wave.open(wav_io, 'wb') as wf:
            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SAMPLE_RATE); wf.writeframes(audio_data)
        wav_io.seek(0)
        transcribed_text = transcribe_audio(wav_io, "live_chunk.wav")
        if transcribed_text:
            typing_queue.put(transcribed_text + " ")

# --- Modus 2: Manuelle Aufnahme (ÜBERARBEITET) ---
class ManualRecorder:
    def __init__(self):
        self.audio_buffer = bytearray()
        self.stream = None

    def audio_callback(self, indata, frames, time, status):
        if status: print(f"Audio-Status: {status}")
        self.audio_buffer.extend(indata.tobytes())

    def start(self):
        self.audio_buffer.clear()
        self.stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype='int16', callback=self.audio_callback
        )
        self.stream.start()

    def stop(self):
        if self.stream:
            self.stream.stop(); self.stream.close(); self.stream = None
            if self.audio_buffer:
                audio_data_copy = self.audio_buffer[:]
                threading.Thread(target=self.transcribe_and_queue, args=(audio_data_copy,)).start()
    
    def transcribe_and_queue(self, audio_data):
        # --- Audio-Analyse mit pydub ---
        try:
            # 1. Konvertiere Rohdaten in ein pydub AudioSegment
            audio_segment = AudioSegment(
                data=audio_data,
                sample_width=2,  # 16-bit
                frame_rate=SAMPLE_RATE,
                channels=1
            )

            # 2. Prüfe, ob das Segment überhaupt hörbar ist (lauter als -60dBFS)
            # Dies ist ein schneller Check, um komplett leere Aufnahmen zu verwerfen.
            if audio_segment.dBFS < -60:
                print("Aufnahme ist zu leise oder komplett still. Wird nicht transkribiert.")
                play_sound_async('stop_rec.wav') # Signalton, dass nichts passiert
                return

            # 3. Entferne Stille vom Anfang und Ende der Aufnahme
            # Wir suchen nach stillen Teilen, die leiser als -40dBFS und mindestens 700ms lang sind.
            non_silent_chunks = split_on_silence(
                audio_segment,
                min_silence_len=700,
                silence_thresh=-40
            )

            # 4. Wenn nach dem Entfernen der Stille nichts mehr übrig ist, abbrechen.
            if not non_silent_chunks:
                print("Aufnahme besteht nur aus Stille. Wird nicht transkribiert.")
                play_sound_async('stop_rec.wav')
                return
            
            # 5. Füge die sprachhaltigen Teile wieder zu einem Segment zusammen
            processed_segment = sum(non_silent_chunks)

            # --- Senden der bereinigten Daten ---
            wav_io = io.BytesIO()
            processed_segment.export(wav_io, format="wav")
            wav_io.seek(0)
            
            transcribed_text = transcribe_audio(wav_io, "manual_recording.wav")
            if transcribed_text:
                typing_queue.put(transcribed_text)

        except Exception as e:
            print(f"Fehler bei der Audioverarbeitung: {e}")

# --- Haupt-Steuerung ---
vad_processor = None
vad_thread = None
manual_recorder = None

def toggle_recording(icon_on, icon_off):
    global is_recording, vad_processor, vad_thread, manual_recorder
    with recording_lock:
        if not is_recording:
            is_recording = True
            play_sound_async('start_rec.wav')
            tray_icon.icon = icon_on
            if is_streaming_mode:
                vad_processor = VADAudio()
                vad_thread = threading.Thread(target=vad_processor.start); vad_thread.daemon = True; vad_thread.start()
            else:
                manual_recorder = ManualRecorder(); manual_recorder.start()
        else:
            is_recording = False
            play_sound_async('stop_rec.wav')
            tray_icon.icon = icon_off
            if is_streaming_mode:
                if vad_processor: vad_processor.stop()
                if vad_thread: vad_thread.join(timeout=1.0)
                vad_processor = None; vad_thread = None
            else:
                if manual_recorder: manual_recorder.stop()
                manual_recorder = None

def setup_tray_icon(image_off):
    global tray_icon, is_streaming_mode
    def on_quit_callback(icon, item):
        icon.stop()
        typing_queue.put(None)

    def get_mode_text(item):
        return "Modus: Live" if is_streaming_mode else "Modus: Manuell"

    def toggle_mode(icon, item):
        global is_streaming_mode
        if not is_recording:
            is_streaming_mode = not is_streaming_mode
            icon.update_menu()
        else:
            print("Modus kann nicht während einer Aufnahme geändert werden.")

    menu = pystray.Menu(pystray.MenuItem(get_mode_text, toggle_mode), pystray.MenuItem('Beenden', on_quit_callback))
    icon = pystray.Icon("DictationApp", image_off, "Diktier-Assistent", menu)
    tray_icon = icon
    icon.run()

def main():
    # --- Start-Check für API-Schlüssel ---
    if not os.environ.get("GROQ_API_KEY"):
        print("--- WICHTIGER HINWEIS ---")
        print("Der GROQ_API_KEY wurde nicht gefunden.")
        print("Für die Nutzung dieses Programms benötigen Sie einen eigenen API-Schlüssel von Groq.")
        print("\nSo richten Sie ihn ein:")
        print("1. Erstellen Sie eine Kopie der Datei '.env.example' und benennen Sie sie in '.env' um.")
        print("2. Öffnen Sie die neue '.env'-Datei.")
        print("3. Ersetzen Sie 'DEIN_EIGENER_API_KEY_HIER_EINFUEGEN' mit Ihrem persönlichen Schlüssel von der Groq-Website.")
        print("4. Speichern Sie die Datei und starten Sie das Programm erneut.")
        input("\nDrücken Sie Enter, um das Programm zu beenden.")
        sys.exit()

    image_off, image_on = create_images()
    generate_soft_beep('start_rec.wav', frequency=262, duration_s=0.1, volume_percent=60)
    generate_soft_beep('stop_rec.wav', frequency=196, duration_s=0.15, volume_percent=60)
    generate_soft_beep('success.wav', frequency=523, duration_s=0.1, volume_percent=50) # NEU: Erfolgs-Ton

    tray_thread = threading.Thread(target=setup_tray_icon, args=(image_off,)); tray_thread.daemon = True; tray_thread.start()
    pasting_thread = threading.Thread(target=pasting_worker); pasting_thread.daemon = True; pasting_thread.start()

    hotkey_combination = 'ctrl+space'
    
    # Der neue Hotkey-Listener mit der 'keyboard'-Bibliothek
    def on_hotkey_activated():
        toggle_recording(image_on, image_off)
        
    system_keyboard.add_hotkey(hotkey_combination, on_hotkey_activated)

    print(f"Diktier-Assistent gestartet. Hotkey: Strg + Leertaste")
    
    # Wir brauchen eine Möglichkeit, das Hauptprogramm am Leben zu halten.
    # pystray.run() blockiert den Hauptthread, also ist das ideal.
    # Da wir es schon im tray_thread laufen haben, muss der Hauptthread nur warten.
    try:
        # Halte den Hauptthread am Leben, bis das Tray-Icon beendet wird.
        tray_thread.join()
    except KeyboardInterrupt:
        print("Programm wird beendet.")
    finally:
        # Beende den Pasting-Worker-Thread sauber
        typing_queue.put(None)
        system_keyboard.remove_all_hotkeys()

if __name__ == "__main__":
    main()
