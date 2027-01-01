"""Read-only bridge to the locally installed native selector."""
import re
import json
import requests
from fastapi.responses import FileResponse, JSONResponse, Response
from bridge import ROOT, URL

MODULES = frozenset(("anima_gallery_selector.js anima_image_utils.js anima_promo_links.js "
    "anima_selector_ui.js anima_character_selector.js character_data.js character_official_data.json "
    "anima_tag_selectors.js background_data.js clothing_data.js pose_data.js qianteng_data.js "
    "raven_data.js composition_style_data.js anima_my_tags.js i18n.js").split())

def module(name):
    if name not in MODULES:
        return Response(status_code=404)
    base = (ROOT / "custom_nodes" / "Comfyui-Anima-Tools" / "js").resolve()
    path = (base / name).resolve()
    if path.parent != base or not path.is_file():
        return Response(status_code=404)
    return FileResponse(path, media_type="application/json" if name.endswith(".json") else "text/javascript")

def local_library(request, name):
    if request.headers.get("sec-fetch-site") != "same-origin":
        return Response(status_code=403)
    if name in {"favorites", "my-tags"}:
        if request.headers.get("x-hueloom-selector") != "read":
            return Response(status_code=403)
        limit, expected = 16 * 1024 * 1024, "application/json"
    elif re.fullmatch(r"my-tags/cover/[0-9a-f]{32}\.webp", name):
        limit, expected = 4 * 1024 * 1024, "image/webp"
    else:
        return Response(status_code=404)
    if request.url.query:
        return Response(status_code=400)
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(URL + "/anima-tools/" + name, timeout=(2,5), stream=True,
                             allow_redirects=False) as upstream:
                if upstream.status_code != 200:
                    return Response(status_code=404 if upstream.status_code == 404 else 503)
                if upstream.headers.get("Content-Type","").split(";",1)[0] != expected:
                    return Response(status_code=502)
                data = bytearray()
                for chunk in upstream.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > limit:
                        return Response(status_code=413)
        if name == "my-tags":
            value = json.loads(data)
            return JSONResponse({"path":"","categories":value["categories"],"items":value["items"]})
        if name == "favorites":
            value = json.loads(data)
            allowed = {"character", "clothing", "pose", "background", "qianteng", "raven", "composition_style", "my_tags"}
            return JSONResponse({key: value[key] for key in allowed if key in value})
        return Response(bytes(data),media_type=expected)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return Response(status_code=503)
