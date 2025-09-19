import base64
import io
import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from flask import Flask, abort, jsonify, render_template, request, send_file
from mutagen import File
from mutagen.id3 import (
    APIC,
    TIT2,
    TALB,
    TPE1,
    TPE2,
    TCON,
    COMM,
    USLT,
    ID3NoHeaderError,
    ID3,
)
from mutagen.oggopus import OggOpus
from mutagen.flac import Picture

app = Flask(__name__)


def navidrome_db_connector() -> sqlite3.Connection:
    """
    Open a connection to the Navidrome SQLite database.
    Ensures rows are accessible as dictionaries and handles text decoding errors.
    """
    conn = sqlite3.connect("navidrome.db")
    conn.row_factory = sqlite3.Row
    conn.text_factory = lambda b: b.decode(errors="replace")
    return conn


@app.route("/schemas")
def get_schema():
    """
    Return the database schema (tables and columns) as JSON.
    Useful for introspection/debugging.
    """
    conn = navidrome_db_connector()
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [row[0] for row in cursor.fetchall()]

    schema: Dict[str, List[str]] = {}
    for table in tables:
        cursor.execute(f"PRAGMA table_info({table});")
        columns = [col[1] for col in cursor.fetchall()]
        schema[table] = columns

    conn.close()
    return jsonify(schema)


def get_all_media() -> List[Dict[str, Any]]:
    """
    Return a list of media entries from the Navidrome database.
    Only selected fields are included for editing.
    """
    conn = navidrome_db_connector()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT path, title, artist, album, album_artist, genre,
               track_number, disc_number, comment, lyrics, release_year
        FROM media_file
        ORDER BY path ASC
        """
    )
    results = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return results


def get_embedded_artwork(file_path: str) -> Tuple[Optional[bytes], Optional[str]]:
    """
    Extract embedded cover artwork from an audio file.

    Supports MP3 (ID3 APIC), Opus (Vorbis METADATA_BLOCK_PICTURE),
    and FLAC (pictures).
    Returns (image_data, mime_type) if found, otherwise (None, None).
    """
    audio = File(file_path)
    if not audio:
        return None, None

    ext = file_path.lower()

    # MP3: ID3 tags with APIC frames
    if ext.endswith(".mp3"):
        try:
            tags = ID3(file_path)
        except Exception:
            return None, None
        for frame in tags.getall("APIC"):
            return frame.data, frame.mime

    # Opus: base64-encoded METADATA_BLOCK_PICTURE
    if ext.endswith(".opus") and "metadata_block_picture" in audio:
        try:
            pic_data = base64.b64decode(audio["metadata_block_picture"][0])
            pic = Picture(pic_data)
            return pic.data, pic.mime
        except Exception:
            return None, None

    # FLAC: pictures attribute
    if hasattr(audio, "pictures") and audio.pictures:
        pic = audio.pictures[0]
        return pic.data, pic.mime

    return None, None


@app.route("/cover/<path:file_path>")
def cover(file_path: str):
    """
    Serve the embedded cover art for a given audio file.
    """
    image_data, mime = get_embedded_artwork(file_path)
    if image_data:
        return send_file(io.BytesIO(image_data), mimetype=mime or "image/jpeg")
    abort(404)


@app.route("/update", methods=["POST"])
def update_metadata():
    """
    Update metadata of a given audio file (MP3 or Opus).
    Accepts form data for common fields like title, album, artist, etc.
    """
    file_path = request.form.get("path")
    if not file_path:
        return jsonify({"error": "No file path"}), 400

    # Prefix with music folder
    file_path = f"Music/{file_path}"
    audio = File(file_path, easy=False)
    if audio is None:
        return jsonify({"error": "Unsupported file"}), 400

    ext = file_path.lower()

    # Update textual tags
    for key, value in request.form.items():
        if key in ["path", "cover"]:
            continue
        if not value.strip():
            continue

        if ext.endswith(".mp3"):
            try:
                if not audio.tags:
                    audio.add_tags()
            except ID3NoHeaderError:
                audio.add_tags()

            if key == "title":
                audio.tags["TIT2"] = TIT2(encoding=3, text=value)
            elif key == "album":
                audio.tags["TALB"] = TALB(encoding=3, text=value)
            elif key == "artist":
                audio.tags["TPE1"] = TPE1(encoding=3, text=value)
            elif key == "album_artist":
                audio.tags["TPE2"] = TPE2(encoding=3, text=value)
            elif key == "genre":
                audio.tags["TCON"] = TCON(encoding=3, text=value)
            elif key == "comment":
                audio.tags["COMM"] = COMM(encoding=3, lang="eng", desc="", text=value)
            elif key == "lyrics":
                audio.tags["USLT"] = USLT(encoding=3, lang="eng", desc="", text=value)

        elif ext.endswith(".opus"):
            if not isinstance(audio, OggOpus):
                return jsonify({"error": "Not an Opus file"}), 400
            if not audio.tags:
                audio.add_tags()
            audio.tags[key] = [value]

    # TODO: Re-enable cover art upload handling here if needed

    audio.save()
    return jsonify({"status": "ok", "file": file_path})


@app.route("/")
def index():
    """
    Render the main metadata editor UI with a list of media items.
    """
    items = get_all_media()
    return render_template("layout.html", items=items, items_json=json.dumps(items))


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=4534)
