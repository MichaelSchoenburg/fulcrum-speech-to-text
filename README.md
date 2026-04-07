# Fulcrum Speech-to-Text

Ein Diktier-Assistent, der die [Groq Speech-to-Text API](https://console.groq.com/docs/speech-to-text) für schnelle und präzise Transkriptionen nutzt.

## Features

-   **Zwei Modi:** Live-Streaming mit automatischer Pausenerkennung (VAD) und manueller Aufnahmemodus.
-   **Systemweiter Hotkey:** Starten und stoppen Sie die Aufnahme von überall mit `Strg + Leertaste`.
-   **Visuelles Feedback:** Ein Tray-Icon zeigt den aktuellen Aufnahmestatus an.
-   **Sichere Texteingabe:** Fügt den transkribierten Text über die Zwischenablage ein, ohne die ursprüngliche Zwischenablage zu überschreiben.

## Installation & Konfiguration

1.  **Repository klonen:**
    ```bash
    git clone https://github.com/ihr-benutzername/fulcrum-speech-to-text.git
    cd fulcrum-speech-to-text
    ```

2.  **Abhängigkeiten installieren:**
    Es wird empfohlen, eine virtuelle Umgebung zu verwenden.
    ```bash
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1 
    pip install -r requirements.txt
    ```

3.  **API-Schlüssel konfigurieren (WICHTIG):**
    Dieses Programm benötigt einen API-Schlüssel des Anbieters Groq.

    a. Erstellen Sie eine Kopie der Datei `.env.example` und nennen Sie die Kopie `.env`.
    
    b. Öffnen Sie die neue `.env`-Datei mit einem Texteditor.

    c. Ersetzen Sie den Platzhalter `DEIN_EIGENER_API_KEY_HIER_EINFUEGEN` mit Ihrem persönlichen API-Schlüssel, den Sie auf der [Groq-Website](https://console.groq.com/keys) erhalten.

4.  **Programm starten:**
    ```bash
    python main.py
    ```

## Nutzung

-   **Hotkey:** Drücken Sie `Strg + Leertaste`, um die Aufnahme zu starten oder zu stoppen.
-   **Modus wechseln:** Klicken Sie mit der rechten Maustaste auf das Icon in der Taskleiste, um zwischen dem Live- und dem manuellen Modus zu wechseln. Dies ist nur möglich, wenn keine Aufnahme läuft.
-   **Beenden:** Klicken Sie mit der rechten Maustaste auf das Tray-Icon und wählen Sie "Beenden".

## Technologie

Die Spracherkennung basiert auf der [Groq Speech-to-Text API](https://console.groq.com/docs/speech-to-text), die das Whisper-Modell von OpenAI hostet und extrem niedrige Latenzzeiten bietet.

---

Dictation Tool leveraging AI by Fulcrum.
