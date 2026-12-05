"""The FPP calls the playback worker needs, checked against FPP 10.4's source (5 Dec 2026):
  POST   /api/file/Music/<name>, /api/file/Sequences/<name>   upload (as tools/fpp_bundle.py does)
  POST   /api/playlist/<name>                                  create/replace a playlist
  POST   /api/command  {"command": "Insert Playlist After Current", "args": [name, "-1", "-1", "false"]}
         (src/commands/PlaylistCommands.cpp; when FPP is idle it starts the playlist straight away;
          FPP holds ONE inserted playlist, so a second insert replaces the first)
  GET    /api/fppd/status                                      what's playing
  DELETE /api/file/<dir>/<name>, /api/playlist/<name>           tidy up
Basic auth user "admin" with the player's UI password (add-on option fpp_password).
"""

from __future__ import annotations

import base64
import json
import urllib.parse
import urllib.request

INSERT_COMMAND = "Insert Playlist After Current"


class FPP:
    def __init__(self, host: str, password: str = "", timeout: float = 20.0) -> None:
        self.api = f"http://{host}/api"
        self.timeout = timeout
        self.headers = {}
        if password:
            token = base64.b64encode(f"admin:{password}".encode()).decode()
            self.headers["Authorization"] = f"Basic {token}"

    def _call(self, method: str, path: str, body: bytes | None = None, ctype: str = "application/json") -> bytes:
        headers = dict(self.headers)
        if body is not None:
            headers["Content-Type"] = ctype
        req = urllib.request.Request(self.api + path, body, headers, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return r.read()

    @staticmethod
    def q(name: str) -> str:
        return urllib.parse.quote(name)

    def status(self) -> dict:
        return json.loads(self._call("GET", "/fppd/status"))

    def upload(self, folder: str, name: str, data: bytes) -> None:
        self._call("POST", f"/file/{folder}/{self.q(name)}", data, "application/octet-stream")

    def save_playlist(self, name: str, playlist: dict) -> None:
        self._call("POST", f"/playlist/{self.q(name)}", json.dumps(playlist).encode())

    def insert_after_current(self, playlist: str) -> str:
        body = json.dumps({"command": INSERT_COMMAND, "args": [playlist, "-1", "-1", "false"]}).encode()
        return self._call("POST", "/command", body).decode(errors="replace")

    def delete_file(self, folder: str, name: str) -> None:
        self._call("DELETE", f"/file/{folder}/{self.q(name)}")

    def delete_playlist(self, name: str) -> None:
        self._call("DELETE", f"/playlist/{self.q(name)}")


def message_playlist(name: str, sequence: str, media: str) -> dict:
    """One 'both' item (sequence + its audio), shaped like the show's own playlists
    (fpp/site-a/playlists/*.json)."""
    return {
        "name": name, "version": 4, "repeat": 0, "loopCount": 0, "random": 0,
        "desc": "Viewer message (made by the stair_tree_messages add-on; deleted after it plays)",
        "globalPauseBetweenSequencesMS": 0, "empty": False, "leadIn": [], "leadOut": [],
        "mainPlaylist": [{"type": "both", "enabled": 1, "playOnce": 0, "sequenceName": sequence,
                          "mediaName": media, "videoOut": "--Default--"}],
    }
