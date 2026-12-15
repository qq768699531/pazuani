"""资源目录；仅提供清单和已知剧情资源。"""

import pathlib
import re
from urllib.parse import urlsplit

import app


ROOT_PATH = "/~app03/AssetBundles/v63000"
NAME = re.compile(r"[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)*\Z", re.ASCII)
EVENT_NAME = re.compile(
    r"Event/(?:xml/xml_Event_[0-9]{6}|txt/txt_Event_[0-9]{6}"
    r"|Event_[0-9]{6}_bin)\.assetbundle\Z", re.ASCII
)


class ResourceCatalog:
    def __init__(self, source_root=None, lists=None):
        if source_root is None and lists is None:
            self.files = {}
            self.manifests = {}
            return
        if source_root is None or lists is None:
            raise ValueError("resource root and asset lists must be configured together")
        source_root = pathlib.Path(source_root).resolve(strict=True)
        self.files = {}
        self.manifests = {}
        for manifest_name, source_list in lists.items():
            lines = []
            for row in pathlib.Path(source_list).read_text(encoding="utf-8-sig").splitlines():
                fields = row.split(",")
                if len(fields) < 3 or fields[2] != "1":
                    continue
                category, name = fields[:2]
                if not category.isascii() or not category.isdecimal() or not NAME.fullmatch(name):
                    raise ValueError("invalid source catalog row")
                if not name.startswith("UI/"):
                    continue
                file = source_root.joinpath(*name.split("/")).with_suffix(".assetbundle")
                if not file.is_file():
                    continue
                file = file.resolve(strict=True)
                if not file.is_relative_to(source_root):
                    raise ValueError("resource outside source root")
                self.files[f"{ROOT_PATH}/Android/{name}.assetbundle"] = file
                lines.append(f"{int(category)},{name},1,0,{file.stat().st_size}\n")
            if not lines:
                raise ValueError("no locally available resources")
            self.manifests[f"{ROOT_PATH}/{manifest_name}"] = "".join(lines).encode("ascii")
        event_root = source_root / "Event"
        if event_root.is_dir():
            for candidate in event_root.rglob("*.assetbundle"):
                name = candidate.relative_to(source_root).as_posix()
                if not EVENT_NAME.fullmatch(name):
                    continue
                file = candidate.resolve(strict=True)
                if not file.is_relative_to(source_root) or not file.is_file():
                    raise ValueError("resource outside source root")
                self.files[f"{ROOT_PATH}/Android/{name}"] = file


class ResourceHandler(app.AccountHandler):
    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path in self.server.resource_catalog.manifests:
            if parsed.query:
                self.respond(400, {"error": "invalid request"})
                return
            if self.local_access(allow_adb_reverse=True):
                self.respond(403, {"error": "local access required"})
                return
            self.send_resource(self.server.resource_catalog.manifests[parsed.path], "text/plain; charset=utf-8")
        elif parsed.path in self.server.resource_catalog.files:
            if parsed.query:
                self.respond(400, {"error": "invalid request"})
                return
            if self.local_access(allow_adb_reverse=True):
                self.respond(403, {"error": "local access required"})
                return
            self.send_resource(self.server.resource_catalog.files[parsed.path].read_bytes(), "application/octet-stream")
        else:
            super().do_GET()

    def send_resource(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True
