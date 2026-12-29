import base64
import hashlib
import hmac
import html
import io
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import uuid
from urllib.parse import urlencode, urljoin, urlparse

import requests
from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)


google_slides = Blueprint("google_slides", __name__)
GOOGLE_SLIDES_DIR = Path(__file__).parent / "static" / "google-slides"
GOOGLE_CLIENT_ID_ENV = "GOOGLE_OAUTH_CLIENT_ID"
GOOGLE_CLIENT_SECRET_ENV = "GOOGLE_OAUTH_CLIENT_SECRET"
GOOGLE_REDIRECT_URI_ENV = "GOOGLE_OAUTH_REDIRECT_URI"
GOOGLE_API_KEY_ENV = "GOOGLE_API_KEY"
GOOGLE_PROJECT_NUMBER_ENV = "GOOGLE_PROJECT_NUMBER"
GOOGLE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
MAX_HTML_BYTES = 30 * 1024 * 1024
MAX_PDF_BYTES = 30 * 1024 * 1024
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_COUNT = 300
MAX_TOTAL_IMAGE_BYTES = 100 * 1024 * 1024
MAX_PROXY_ASSET_BYTES = 25 * 1024 * 1024
MAX_SLIDE_COUNT = 300
PDF_PAGE_MAX_DIMENSION = 1280
REQUEST_TIMEOUT = (5, 30)
IMPORT_MODES = {"live", "pdf"}
ASSET_PREFIX = "/API/google-slides/assets"
_ASSET_SLASH = r"(?:\\)?/"
_GOOGLE_SLIDES_ASSET_PATH = re.compile(
    r"^/(?:static/presentation/client/(?:js|css)/[\w.-]+"
    r"|_/presentations/_/(?:js|ss)/k=[^/?#]+(?:/\w+=[^/?#]*)+"
    r"(?:\?cb=\d+)?)$"
)
_GOOGLE_FONTS_CSS_PATH = re.compile(r"^/css2?\?[\w%:;,@.+&=|_-]+$")
_GOOGLE_FONTS_FILE_PATH = re.compile(
    r"^/s/[a-z0-9]+/v\d+/[\w-]+\.(?:woff2?|ttf|otf)$"
)
_ASSET_PATH_IN_HTML = re.compile(
    r"(?:https://docs\.google\.com|(?<![\w.:]))/"
    r"(static/presentation/client|_/presentations/_)/"
)
_ASSET_PATH_ESCAPED_IN_HTML = re.compile(
    r"(?:https:" + _ASSET_SLASH + _ASSET_SLASH + r"docs\.google\.com"
    + _ASSET_SLASH + r"|(?<![\w.:])" + _ASSET_SLASH + r")"
    r"(static" + _ASSET_SLASH + r"presentation" + _ASSET_SLASH
    + r"client|_" + _ASSET_SLASH + r"presentations" + _ASSET_SLASH
    + r"_)" + _ASSET_SLASH
)


class GoogleSlidesError(Exception):
    pass


class GoogleSlidesAccessError(GoogleSlidesError):
    pass


class GoogleSlidesAssetAccessError(GoogleSlidesError):
    pass


def _google_setting(name):
    return current_app.config.get(name) or os.environ.get(name)


class _ImageUrlParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in ("img", "source") and attributes.get("src"):
            self.urls.add(attributes["src"])
        if tag in ("img", "source") and attributes.get("srcset"):
            for entry in attributes["srcset"].split(","):
                self.urls.add(entry.strip().split()[0])
        if attributes.get("style"):
            self.urls.update(
                re.findall(
                    r"""url\(\s*['"]?(https?://[^'")\s]+)""",
                    attributes["style"],
                    flags=re.IGNORECASE,
                )
            )


def extract_google_slides_id(value):
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname not in (
        "docs.google.com",
        "drive.google.com",
    ):
        raise ValueError("Enter a Google Slides URL.")

    match = re.search(
        r"/presentation/(?:u/\d+/)?d/([A-Za-z0-9_-]+)", parsed.path
    )
    if not match:
        match = re.search(r"/file/d/([A-Za-z0-9_-]+)", parsed.path)
    if not match:
        raise ValueError("The URL does not contain a Google Slides presentation ID.")
    return match.group(1)


def _extract_doc_data(embed_html):
    match = re.search(r"docData\s*:\s*\[", embed_html)
    if not match:
        return None

    start = match.end() - 1
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(embed_html)):
        char = embed_html[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(embed_html[start:index + 1])
                except json.JSONDecodeError:
                    return None
    return None


def extract_slide_click_counts(embed_html):
    doc_data = _extract_doc_data(embed_html)
    if not doc_data or len(doc_data) < 2 or not isinstance(doc_data[1], list):
        return None

    click_counts = []
    for slide in doc_data[1]:
        if not isinstance(slide, list) or len(slide) < 8:
            return None
        slide_id = slide[0] or ""
        animation_data = slide[7]
        if not isinstance(animation_data, list):
            return None
        sequences = animation_data[0] if animation_data else []
        if not isinstance(sequences, list):
            return None
        autoplay = bool(animation_data[1]) if isinstance(animation_data, list) and len(animation_data) > 1 else False
        click_count = 0

        for sequence_index, sequence in enumerate(sequences or []):
            steps = sequence[0] if isinstance(sequence, list) and sequence else []
            first_step = steps[0] if steps else []
            targets_slide = (
                isinstance(first_step, list)
                and len(first_step) > 1
                and first_step[1] == slide_id
            )
            if targets_slide or (sequence_index == 0 and autoplay):
                continue
            click_count += 1
        click_counts.append(click_count)

    return click_counts or None


def extract_slide_ids(embed_html):
    doc_data = _extract_doc_data(embed_html)
    if not doc_data or len(doc_data) < 2 or not isinstance(doc_data[1], list):
        return None

    slide_ids = []
    for slide in doc_data[1]:
        if not isinstance(slide, list) or not slide or not slide[0]:
            return None
        slide_ids.append(str(slide[0]))
    return slide_ids or None


def _allowed_google_host(host):
    return (
        host == "google.com"
        or host.endswith(".google.com")
        or host == "googleusercontent.com"
        or host.endswith(".googleusercontent.com")
        or host in ("fonts.googleapis.com", "fonts.gstatic.com")
    )


def _google_get(url, access_token, max_bytes, expected_type):
    current_url = url
    for _ in range(6):
        parsed = urlparse(current_url)
        if parsed.hostname == "accounts.google.com":
            raise GoogleSlidesAccessError(
                "This presentation isn't publicly accessible."
            )
        if parsed.scheme != "https" or not parsed.hostname or not _allowed_google_host(parsed.hostname):
            raise GoogleSlidesError("Google returned an unsupported asset URL.")

        headers = {}
        if access_token and parsed.hostname == "docs.google.com":
            headers["Authorization"] = "Bearer " + access_token

        try:
            response = requests.get(
                current_url,
                headers=headers,
                allow_redirects=False,
                stream=True,
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise GoogleSlidesError("Could not retrieve the Google Slides import data.") from exc

        if response.is_redirect:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise GoogleSlidesError("Google returned an invalid redirect.")
            current_url = urljoin(current_url, location)
            continue

        if response.status_code != 200:
            response.close()
            if response.status_code in (401, 403, 404):
                raise GoogleSlidesAccessError(
                    "This presentation isn't publicly accessible."
                )
            raise GoogleSlidesError(
                "Google Slides import failed with HTTP " + str(response.status_code) + "."
            )

        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if expected_type and not content_type.startswith(expected_type):
            response.close()
            raise GoogleSlidesError("Google returned an unexpected file type.")

        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                declared_size = int(content_length)
            except ValueError as exc:
                response.close()
                raise GoogleSlidesError("Google returned an invalid file size.") from exc
            if declared_size > max_bytes:
                response.close()
                raise GoogleSlidesError("A Google Slides import file is too large.")

        chunks = []
        size = 0
        try:
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                size += len(chunk)
                if size > max_bytes:
                    raise GoogleSlidesError("A Google Slides import file is too large.")
                chunks.append(chunk)
        except requests.RequestException as exc:
            raise GoogleSlidesError("Could not download a Google Slides import file.") from exc
        finally:
            response.close()
        if expected_type == "text/html" and urlparse(current_url).hostname != "docs.google.com":
            raise GoogleSlidesError("Google returned a sign-in page instead of the presentation.")
        return b"".join(chunks), content_type

    raise GoogleSlidesError("Google Slides returned too many redirects.")


def _image_urls(embed_html):
    parser = _ImageUrlParser()
    parser.feed(embed_html)
    for match in re.finditer(r"https?://[^\"'<>\s\\]+", embed_html):
        if embed_html.startswith((r"\u003d", r"\x3d"), match.end()):
            continue
        parser.urls.add(match.group(0).rstrip(".,;)]}"))
    for match in re.finditer(r"https?:\\?/\\?/[^\"'<>\s]+", embed_html):
        parser.urls.add(match.group(0).replace(r"\/", "/").rstrip(".,;)]}"))

    urls = []
    for value in parser.urls:
        decoded = html.unescape(value)
        decoded = re.split(
            r"\\+(?:x22|u0022|x3e|u003e|x3c|u003c)", decoded, maxsplit=1
        )[0]
        decoded = decoded.replace(r"\/", "/")
        decoded = decoded.replace(r"\\u003d", "=").replace(r"\\x3d", "=")
        decoded = decoded.replace(r"\u003d", "=").replace(r"\x3d", "=")
        if decoded.startswith("//"):
            decoded = "https:" + decoded
        parsed = urlparse(decoded)
        if not parsed.scheme and parsed.path.startswith("/slides-images-rt/"):
            urls.append(decoded)
            continue
        if (
            parsed.scheme == "https"
            and parsed.hostname
            and (
                parsed.hostname == "googleusercontent.com"
                or parsed.hostname.endswith(".googleusercontent.com")
                or (
                    parsed.hostname == "docs.google.com"
                    and parsed.path.startswith("/slides-images-rt/")
                )
            )
        ):
            urls.append(decoded)
    return sorted(set(urls))


def _cache_images(embed_html, access_token, import_id, origin):
    urls = _image_urls(embed_html)
    if len(urls) > MAX_IMAGE_COUNT:
        raise GoogleSlidesError("This presentation contains too many image assets.")

    replacements = {}
    assets_dir = GOOGLE_SLIDES_DIR / import_id / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    total_size = 0
    for image_url in urls:
        image_request_url = urljoin("https://docs.google.com/", image_url)
        try:
            image_data, content_type = _google_get(
                image_request_url, access_token, MAX_IMAGE_BYTES, "image/"
            )
        except GoogleSlidesAccessError as exc:
            raise GoogleSlidesAssetAccessError(
                "A slide or image in this presentation isn't shared properly. "
                "Check the presentation and asset sharing permissions and try again."
            ) from exc
        total_size += len(image_data)
        if total_size > MAX_TOTAL_IMAGE_BYTES:
            raise GoogleSlidesError("This presentation contains too many image assets.")
        extensions = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/gif": ".gif",
            "image/webp": ".webp",
            "image/svg+xml": ".svg",
        }
        extension = extensions.get(content_type)
        if not extension:
            raise GoogleSlidesError("Google returned an unsupported slide image.")
        name = hashlib.sha256(image_request_url.encode("utf-8")).hexdigest() + extension
        (assets_dir / name).write_bytes(image_data)
        replacements[image_url] = f"{origin}/static/google-slides/{import_id}/assets/{name}"

    for original_url, local_url in replacements.items():
        variants = (
            original_url,
            original_url.replace("/", r"\/"),
            original_url.replace("=", r"\u003d"),
            original_url.replace("=", r"\x3d"),
            original_url.replace("=", r"\\u003d"),
            original_url.replace("=", r"\\x3d"),
            original_url.replace("/", r"\/").replace("=", r"\u003d"),
            original_url.replace("/", r"\/").replace("=", r"\x3d"),
        )
        for variant in variants:
            embed_html = embed_html.replace(variant, local_url)
            embed_html = embed_html.replace(
                variant.replace("/", r"\/"),
                local_url.replace("/", r"\/"),
            )
    return embed_html


def _render_pdf_pages(pdf_data, import_id):
    import pypdfium2

    try:
        document = pypdfium2.PdfDocument(pdf_data)
    except (pypdfium2.PdfiumError, ValueError) as exc:
        raise GoogleSlidesError("Google returned an invalid Slides PDF.") from exc

    if not len(document) or len(document) > MAX_SLIDE_COUNT:
        document.close()
        raise GoogleSlidesError("Google's PDF export had an invalid slide count.")

    pages_dir = GOOGLE_SLIDES_DIR / import_id / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    page_urls = []
    try:
        title = document.get_metadata_value("Title") or ""
        for page_index in range(len(document)):
            page = document[page_index]
            try:
                width, height = page.get_size()
                if width <= 0 or height <= 0:
                    raise GoogleSlidesError("Google returned an invalid PDF page size.")
                scale = min(
                    PDF_PAGE_MAX_DIMENSION / width,
                    PDF_PAGE_MAX_DIMENSION / height,
                )
                bitmap = page.render(scale=scale)
                try:
                    image_data = io.BytesIO()
                    bitmap.to_pil().save(
                        image_data, format="JPEG", quality=85, optimize=True
                    )
                    (pages_dir / f"{page_index}.jpg").write_bytes(
                        image_data.getvalue()
                    )
                finally:
                    bitmap.close()
            finally:
                page.close()
            page_urls.append(
                f"/static/google-slides/{import_id}/pages/{page_index}.jpg"
            )
    except (pypdfium2.PdfiumError, OSError, ValueError) as exc:
        raise GoogleSlidesError("Could not render the Google Slides PDF.") from exc
    finally:
        document.close()

    return page_urls, title


def _create_pdf_import(presentation_id, access_token):
    import_id = uuid.uuid4().hex
    pdf_url = (
        "https://docs.google.com/feeds/download/presentations/Export?"
        + urlencode({"id": presentation_id, "exportFormat": "pdf"})
        if access_token
        else f"https://docs.google.com/presentation/d/{presentation_id}/export/pdf"
    )
    pdf_data, _ = _google_get(
        pdf_url, access_token, MAX_PDF_BYTES, "application/pdf"
    )
    import_dir = GOOGLE_SLIDES_DIR / import_id
    import_dir.mkdir(parents=True, exist_ok=True)
    try:
        page_urls, title = _render_pdf_pages(pdf_data, import_id)
    except GoogleSlidesError:
        shutil.rmtree(import_dir)
        raise

    return {
        "type": "google-slides-pdf",
        "id": -1,
        "manual": True,
        "import_id": import_id,
        "title": html.escape(title, quote=False)
        or "Google Slides (Static PDF Backup)",
        "notes": "",
        "style": {
            "align": "center",
            "background": "",
            "bgcolor": "",
            "color": "",
            "fragment": 0,
            "opacity": 1,
        },
        "content": [
            {"name": f"Slide {index + 1}", "image_url": url}
            for index, url in enumerate(page_urls)
        ],
    }


def _create_import(presentation_id, access_token, import_mode):
    if import_mode not in IMPORT_MODES:
        raise GoogleSlidesError("Choose a valid Google Slides import style.")

    creator = _create_local_import if import_mode == "live" else _create_pdf_import
    try:
        return creator(presentation_id, None)
    except GoogleSlidesAccessError:
        if not access_token:
            raise
        return creator(presentation_id, access_token)


def _rewrite_google_asset_host(content, host, source, origin):
    pattern = re.compile(
        r"(?:https:)?" + _ASSET_SLASH + _ASSET_SLASH
        + re.escape(host) + _ASSET_SLASH
    )
    local_prefix = f"{origin}{ASSET_PREFIX}/{source}/"

    def replace(match):
        if r"\/" in match.group(0):
            return local_prefix.replace("/", r"\/")
        return local_prefix

    return pattern.sub(replace, content)


def _rewrite_embed_assets(embed_html, origin):
    def rewrite_viewer_asset(match):
        path = match.group(1).replace(r"\/", "/")
        local_url = f"{origin}{ASSET_PREFIX}/gslide/{path}/"
        if r"\/" in match.group(0):
            return local_url.replace("/", r"\/")
        return local_url

    embed_html = _ASSET_PATH_IN_HTML.sub(rewrite_viewer_asset, embed_html)
    embed_html = _ASSET_PATH_ESCAPED_IN_HTML.sub(rewrite_viewer_asset, embed_html)
    embed_html = _rewrite_google_asset_host(
        embed_html, "fonts.googleapis.com", "gfonts-css", origin
    )
    return _rewrite_google_asset_host(
        embed_html, "fonts.gstatic.com", "gfonts", origin
    )


def _asset_target(source, path_and_query):
    if source == "gslide" and _GOOGLE_SLIDES_ASSET_PATH.fullmatch(path_and_query):
        return "https://docs.google.com" + path_and_query
    if source == "gfonts-css" and _GOOGLE_FONTS_CSS_PATH.fullmatch(path_and_query):
        return "https://fonts.googleapis.com" + path_and_query
    if source == "gfonts" and _GOOGLE_FONTS_FILE_PATH.fullmatch(path_and_query):
        return "https://fonts.gstatic.com" + path_and_query
    return None


def _asset_content_type(source, path_and_query):
    if source == "gfonts-css" or path_and_query.endswith(".css"):
        return "text/css"
    if source == "gfonts":
        extension = Path(urlparse(path_and_query).path).suffix
        return {
            ".woff2": "font/woff2",
            ".woff": "font/woff",
            ".ttf": "font/ttf",
            ".otf": "font/otf",
        }[extension]
    return "application/javascript"


def _valid_asset_content_type(source, path_and_query, content_type):
    if source == "gfonts-css" or path_and_query.endswith(".css"):
        return content_type.startswith("text/css")
    if source == "gfonts":
        return content_type.startswith(("font/", "application/font-woff", "application/octet-stream"))
    return content_type.startswith(
        ("application/javascript", "text/javascript", "application/x-javascript")
    )


def _rewrite_cached_css(css):
    css = _rewrite_google_asset_host(css, "fonts.googleapis.com", "gfonts-css", "")
    return _rewrite_google_asset_host(css, "fonts.gstatic.com", "gfonts", "")


@google_slides.get("/assets/<source>/<path:asset_path>")
def serve_google_slides_asset(source, asset_path):
    try:
        query = request.query_string.decode("ascii")
    except UnicodeDecodeError:
        return "Invalid Google Slides asset URL.", 400

    path_and_query = "/" + asset_path
    if query:
        path_and_query += "?" + query
    upstream_url = _asset_target(source, path_and_query)
    if not upstream_url:
        return "Google Slides asset not found.", 404

    extension = Path(urlparse(path_and_query).path).suffix or ".js"
    cache_name = hashlib.sha256(
        (source + path_and_query).encode("utf-8")
    ).hexdigest() + extension
    cache_path = GOOGLE_SLIDES_DIR / "_proxy_cache" / source / cache_name
    content_type = _asset_content_type(source, path_and_query)

    if cache_path.is_file():
        asset_data = cache_path.read_bytes()
    else:
        try:
            asset_data, upstream_type = _google_get(
                upstream_url, None, MAX_PROXY_ASSET_BYTES, ""
            )
        except GoogleSlidesError:
            return "Google Slides viewer asset could not be loaded.", 502
        if not _valid_asset_content_type(source, path_and_query, upstream_type):
            return "Google returned an unexpected viewer asset type.", 502
        if content_type == "text/css":
            try:
                asset_data = _rewrite_cached_css(
                    asset_data.decode("utf-8")
                ).encode("utf-8")
            except UnicodeDecodeError:
                return "Google returned invalid viewer styles.", 502
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(asset_data)

    response = current_app.response_class(
        asset_data,
        mimetype=content_type,
    )
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _exchange_code(code, verifier):
    payload = {
        "client_id": _google_setting(GOOGLE_CLIENT_ID_ENV),
        "client_secret": _google_setting(GOOGLE_CLIENT_SECRET_ENV),
        "code": code,
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": _google_setting(GOOGLE_REDIRECT_URI_ENV),
    }
    try:
        response = requests.post(
            "https://oauth2.googleapis.com/token",
            data=payload,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise GoogleSlidesError("Could not complete Google sign-in.") from exc

    if response.status_code != 200:
        raise GoogleSlidesError("Google rejected the authorization request.")
    try:
        token_data = response.json()
    except ValueError as exc:
        raise GoogleSlidesError("Google returned an invalid authorization response.") from exc
    access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
    if not access_token:
        raise GoogleSlidesError("Google did not provide an access token.")
    return access_token


def _pkce_verifier(state):
    secret = current_app.secret_key
    key = secret.encode("utf-8") if isinstance(secret, str) else secret
    verifier_bytes = hmac.new(key, state.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(verifier_bytes).decode("ascii").rstrip("=")


def _popup_response(payload, status=200):
    safe_payload = json.dumps(payload).replace("<", "\\u003c")
    document = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Google Slides import</title></head>
<body><p id="status">Returning to the presentation…</p>
<script>
const result = {safe_payload};
if (window.opener) {{
    window.opener.postMessage(result, window.location.origin);
    if (!result.requires_oauth) {{
        window.close();
    }}
}} else {{
    document.getElementById('status').textContent = result.error || 'Import complete. You may close this window.';
}}
</script></body></html>"""
    response = current_app.response_class(document, status=status, mimetype="text/html")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _import_response(payload, status=200):
    if request.accept_mimetypes.best == "application/json":
        response = jsonify(payload)
        response.status_code = status
        response.headers["Cache-Control"] = "no-store"
        return response
    return _popup_response(payload, status)


def _oauth_configured():
    return all(
        _google_setting(name)
        for name in (
            GOOGLE_CLIENT_ID_ENV,
            GOOGLE_CLIENT_SECRET_ENV,
            GOOGLE_REDIRECT_URI_ENV,
        )
    ) and bool(current_app.secret_key)


@google_slides.get("/import")
def google_slides_import_hub():
    picker_config = {
        "clientId": _google_setting(GOOGLE_CLIENT_ID_ENV),
        "apiKey": _google_setting(GOOGLE_API_KEY_ENV),
        "appId": _google_setting(GOOGLE_PROJECT_NUMBER_ENV),
        "importAction": url_for("google_slides.import_google_drive_presentation"),
    }
    return render_template(
        "slides/google_slides_import.html",
        picker_config=picker_config,
        picker_configured=all(
            picker_config[key] for key in ("clientId", "apiKey", "appId")
        ),
    )


def _configured_redirect_uri():
    redirect_uri = _google_setting(GOOGLE_REDIRECT_URI_ENV) or ""
    parsed = urlparse(redirect_uri)
    is_local_http = parsed.scheme == "http" and parsed.hostname in (
        "localhost",
        "127.0.0.1",
    )
    if (
        (parsed.scheme != "https" and not is_local_http)
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path != "/API/google-slides/oauth/callback"
    ):
        return None
    return redirect_uri


@google_slides.post("/drive/import")
def import_google_drive_presentation():
    data = request.get_json(silent=True) or request.form
    presentation_id = data.get("presentation_id", "")
    access_token = data.get("access_token", "")
    import_mode = data.get("import_mode", "live")
    if not presentation_id and data.get("url"):
        try:
            presentation_id = extract_google_slides_id(data["url"])
        except ValueError as exc:
            return _import_response(
                {"type": "google-slides-import", "error": str(exc)},
                400,
            )
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", presentation_id):
        return _import_response(
            {
                "type": "google-slides-import",
                "error": "Google Drive returned an invalid presentation ID.",
            },
            400,
        )
    if (
        not access_token
        or len(access_token) > 8192
        or any(ord(char) < 33 or ord(char) == 127 for char in access_token)
    ):
        return _import_response(
            {
                "type": "google-slides-import",
                "error": "Google sign-in did not provide a valid access token.",
            },
            400,
        )

    try:
        slide = _create_import(presentation_id, access_token, import_mode)
    except GoogleSlidesAccessError:
        return _import_response(
            {
                "type": "google-slides-import",
                "error": "You don't have access to this presentation.",
            },
            403,
        )
    except GoogleSlidesError as exc:
        return _import_response(
            {"type": "google-slides-import", "error": str(exc)},
            400,
        )
    return _import_response({"type": "google-slides-import", "slide": slide})


@google_slides.delete("/import/<import_id>")
def delete_google_slides_import(import_id):
    if not re.fullmatch(r"[a-f0-9]{32}", import_id):
        return jsonify({"error": "Invalid Google Slides import ID."}), 400
    import_dir = GOOGLE_SLIDES_DIR / import_id
    if import_dir.is_dir():
        shutil.rmtree(import_dir)
    return jsonify({"deleted": True})


def _create_local_import(presentation_id, access_token):
    import_id = uuid.uuid4().hex
    embed_url = (
        "https://docs.google.com/presentation/d/"
        + presentation_id
        + "/embed?rm=minimal"
    )
    try:
        embed_bytes, _ = _google_get(
            embed_url, access_token, MAX_HTML_BYTES, "text/html"
        )
        embed_html = embed_bytes.decode("utf-8")
    except GoogleSlidesError:
        raise
    except UnicodeDecodeError as exc:
        raise GoogleSlidesError("Google returned an invalid Slides embed.") from exc

    click_counts = extract_slide_click_counts(embed_html)
    if not click_counts:
        raise GoogleSlidesError("Google Slides returned an unsupported embed format.")
    slide_ids = extract_slide_ids(embed_html)

    import_dir = GOOGLE_SLIDES_DIR / import_id
    import_dir.mkdir(parents=True, exist_ok=True)
    origin = request.url_root.rstrip("/")
    try:
        embed_html = _cache_images(embed_html, access_token, import_id, origin)
        embed_html = _rewrite_embed_assets(embed_html, origin)
    except GoogleSlidesError:
        shutil.rmtree(import_dir)
        raise

    if re.search(r"<head\b[^>]*>", embed_html, flags=re.IGNORECASE):
        embed_html = re.sub(
            r"(<head\b[^>]*>)",
            r'\1<base href="https://docs.google.com/">',
            embed_html,
            count=1,
            flags=re.IGNORECASE,
        )
    else:
        embed_html = '<base href="https://docs.google.com/">' + embed_html
    html_path = import_dir / "embed.html"
    html_path.write_text(embed_html, encoding="utf-8")

    title_match = re.search(
        r"<title\b[^>]*>(.*?)</title>", embed_html or "", flags=re.IGNORECASE | re.DOTALL
    )
    title = re.sub(r"<[^>]*>", "", title_match.group(1)).strip() if title_match else ""

    return {
        "type": "google-slides",
        "id": -1,
        "manual": True,
        "title": html.escape(html.unescape(title), quote=False) or "Google Slides",
        "notes": "",
        "style": {
            "align": "center",
            "background": "",
            "bgcolor": "",
            "color": "",
            "fragment": 0,
            "opacity": 1,
        },
        "content": {
            "import_id": import_id,
            "html_url": f"/static/google-slides/{import_id}/embed.html",
            "slide_click_counts": click_counts,
            "slide_ids": slide_ids or [],
        },
    }


@google_slides.get("/public/start")
def start_public_google_slides_import():
    import_mode = request.args.get("import_mode", "live")
    try:
        presentation_id = extract_google_slides_id(request.args.get("url", ""))
    except ValueError as exc:
        return _import_response(
            {"type": "google-slides-import", "error": str(exc)},
            400,
        )

    try:
        slide = _create_import(presentation_id, None, import_mode)
    except GoogleSlidesAssetAccessError as exc:
        return _import_response(
            {"type": "google-slides-import", "error": str(exc)},
            400,
        )
    except GoogleSlidesAccessError:
        return _import_response(
            {
                "type": "google-slides-import",
                "error": (
                    "This deck isn't publicly accessible. "
                    "Sign in to import a private deck?"
                ),
                "requires_oauth": True,
            },
            401,
        )
    except GoogleSlidesError as exc:
        return _import_response(
            {"type": "google-slides-import", "error": str(exc)},
            400,
        )
    return _import_response({"type": "google-slides-import", "slide": slide})


@google_slides.get("/oauth/start")
def start_google_slides_import():
    import_mode = request.args.get("import_mode", "live")
    if import_mode not in IMPORT_MODES:
        return "Choose a valid Google Slides import style.", 400
    redirect_uri = _configured_redirect_uri()
    if not _oauth_configured() or not redirect_uri:
        return "Google Slides OAuth is not configured on this server.", 503

    try:
        presentation_id = extract_google_slides_id(request.args.get("url", ""))
    except ValueError as exc:
        return str(exc), 400

    state = secrets.token_urlsafe(32)
    verifier = _pkce_verifier(state)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode("ascii")).digest()
    ).decode("ascii").rstrip("=")
    session["google_slides_pending"] = {
        "state": state,
        "presentation_id": presentation_id,
        "import_mode": import_mode,
    }

    query = urlencode(
        {
            "client_id": _google_setting(GOOGLE_CLIENT_ID_ENV),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": GOOGLE_SCOPE,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "online",
            "include_granted_scopes": "true",
        }
    )
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + query)


@google_slides.get("/oauth/callback")
def complete_google_slides_import():
    pending = session.pop("google_slides_pending", None)
    callback_state = request.args.get("state", "")
    if not pending or not secrets.compare_digest(
        str(pending.get("state", "")), callback_state
    ):
        return _popup_response(
            {"type": "google-slides-import", "error": "Google sign-in expired. Please try again."},
            400,
        )
    if request.args.get("error"):
        return _popup_response(
            {"type": "google-slides-import", "error": "Google sign-in was not completed."},
            400,
        )

    code = request.args.get("code")
    if not code:
        return _popup_response(
            {"type": "google-slides-import", "error": "Google did not return an authorization code."},
            400,
        )

    try:
        access_token = _exchange_code(code, _pkce_verifier(callback_state))
        slide = _create_import(
            pending["presentation_id"],
            access_token,
            pending.get("import_mode", "live"),
        )
    except GoogleSlidesError as exc:
        return _popup_response(
            {"type": "google-slides-import", "error": str(exc)},
            400,
        )
    except KeyError:
        return _popup_response(
            {
                "type": "google-slides-import",
                "error": "Google Slides OAuth is not configured on this server.",
            },
            503,
        )
    return _popup_response({"type": "google-slides-import", "slide": slide})
