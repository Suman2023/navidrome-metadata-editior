import base64
import io
import json
import sqlite3
from flask import Flask, abort, jsonify, render_template, request, send_file
from mutagen import File
from mutagen.id3 import APIC, TIT2, TALB, TPE1, TPE2, TCON, COMM, USLT, ID3NoHeaderError
from mutagen.oggopus import OggOpus
import filetype
from mutagen.flac import Picture  # used for Opus picture embedding
from mutagen.id3 import ID3

app = Flask(__name__)


def navidrome_db_connector():
    conn = sqlite3.connect("navidrome.db")
    conn.row_factory = sqlite3.Row
    conn.text_factory = lambda b: b.decode(errors="replace")
    return conn


@app.route("/schemas")
def get_schema():
    conn = navidrome_db_connector()
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [row[0] for row in cursor.fetchall()]

    schema = {}
    for table in tables:
        cursor.execute(f"PRAGMA table_info({table});")
        columns = [col[1] for col in cursor.fetchall()]
        schema[table] = columns

    conn.close()
    return jsonify(schema)


def get_all_media():
    conn = navidrome_db_connector()
    cursor = conn.cursor()
    cursor.execute(
        "Select path,title,artist,album,album_artist,genre,track_number,disc_number,comment,lyrics,release_year from media_file"
    )
    return [dict(row) for row in cursor.fetchall()]


# def get_embedded_artwork(file_path):
#     audio = File(file_path)
#     if not audio:
#         return None

#     # For MP3 (ID3 tags)
#     if audio.tags and "APIC:" in audio.tags:
#         return audio.tags["APIC:"].data  # raw image bytes

#     # For FLAC (pictures)
#     if hasattr(audio, "pictures") and audio.pictures:
#         return audio.pictures[0].data  # raw image bytes

#     return None


# @app.route("/cover/<path:file_path>")
# def cover(file_path):
#     image_data = get_embedded_artwork(file_path)
#     if image_data:
#         return send_file(io.BytesIO(image_data), mimetype="image/jpeg")
#     else:
#         abort(404)


def get_embedded_artwork(file_path):
    audio = File(file_path)
    if not audio:
        return None, None

    ext = file_path.lower()

    # --- MP3 (ID3 tags) ---
    if ext.endswith(".mp3"):
        try:
            tags = ID3(file_path)
        except Exception:
            return None, None

        for frame in tags.getall("APIC"):
            return frame.data, frame.mime  # raw image bytes + mime

    # --- Opus (Vorbis comments with METADATA_BLOCK_PICTURE) ---
    elif ext.endswith(".opus"):
        if "metadata_block_picture" in audio:
            try:
                pic_data = base64.b64decode(audio["metadata_block_picture"][0])
                pic = Picture(pic_data)
                return pic.data, pic.mime
            except Exception:
                return None, None

    # --- FLAC (direct pictures) ---
    elif hasattr(audio, "pictures") and audio.pictures:
        pic = audio.pictures[0]
        return pic.data, pic.mime

    return None, None


@app.route("/cover/<path:file_path>")
def cover(file_path):
    image_data, mime = get_embedded_artwork(file_path)
    if image_data:
        return send_file(io.BytesIO(image_data), mimetype=mime or "image/jpeg")
    else:
        abort(404)


@app.route("/update", methods=["POST"])
def update_metadata():
    file_path = request.form.get("path")
    if not file_path:
        return jsonify({"error": "No file path"}), 400
    file_path = f"Music/{file_path}"
    audio = File(file_path, easy=False)
    if audio is None:
        return jsonify({"error": "Unsupported file"}), 400

    ext = file_path.lower()

    # --- Update tags ---
    for key, value in request.form.items():
        if key in ["path", "cover"]:
            continue
        if not value.strip():
            continue

        # --- MP3 (ID3 tags) ---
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

        # --- Opus (Vorbis comments) ---
        elif ext.endswith(".opus"):
            if not isinstance(audio, OggOpus):
                return jsonify({"error": "Not an Opus file"}), 400
            if not audio.tags:
                audio.add_tags()

            # Vorbis comments are dict-like
            audio.tags[key] = [value]

    # --- Handle cover art upload ---
    # if "cover" in request.files:
    #     cover_file = request.files["cover"]
    # if cover_file and cover_file.filename:
    #     img_data = cover_file.read()
    #     kind = filetype.guess(img_data)
    #     mime = kind.mime if kind else "image/jpeg"

    #     # --- MP3 cover art ---
    #     if ext.endswith(".mp3"):
    #         try:
    #             tags = ID3(file_path)  # load existing ID3
    #         except ID3NoHeaderError:
    #             tags = ID3()  # create new tag container

    #         tags.delall("APIC")  # remove old covers
    #         tags.add(
    #             APIC(
    #                 encoding=3,
    #                 mime=mime,
    #                 type=3,  # front cover
    #                 desc="Cover",
    #                 data=img_data,
    #             )
    #         )

    #         # Save back to file explicitly
    #         tags.save(file_path, v2_version=3)

    #         # --- Opus cover art ---
    #     elif ext.endswith(".opus"):
    #         if not audio.tags:
    #             audio.add_tags()

    #         picture = Picture()
    #         picture.type = 3
    #         picture.mime = mime
    #         picture.desc = "Cover"
    #         picture.data = img_data

    #         encoded = base64.b64encode(picture.write()).decode("ascii")
    #         audio["metadata_block_picture"] = [encoded]

    # --- Save changes ---
    audio.save()
    return jsonify({"status": "ok", "file": file_path})


@app.route("/")
def index():
    items = get_all_media()
    return render_template("layout.html", items=items, items_json=json.dumps(items))


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=4534)
