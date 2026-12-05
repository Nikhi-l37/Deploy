"""
Deploy — Backend Route Scanner
Extracts HTTP endpoints from Node.js (Express/Fastify/Hono/Koa), Python (FastAPI/Flask),
and Go projects so the Built-in API Tester can pre-populate endpoints.
"""
import os
import re
from typing import Any

_SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build",
    ".next", "coverage", "vendor", ".cache", "target", "tests", "test", "__tests__",
}

_ALLOWED_EXTS = {".js", ".mjs", ".cjs", ".ts", ".py", ".go"}
_MAX_FILE_BYTES = 256 * 1024
_MAX_ROUTES = 60

# Node: app.get('/users', ...) / router.post("/login", ...)
_NODE_ROUTE_RE = re.compile(
    r"""\b(?:app|router|fastify|server|api|v1|r)\s*\.\s*(get|post|put|patch|delete)\s*\(\s*["'`]([^"'`\s]+)["'`]""",
    re.IGNORECASE,
)

# Python FastAPI / APIRouter prefix + decorator
_FASTAPI_PREFIX_RE = re.compile(r"""APIRouter\s*\([^)]*prefix\s*=\s*["']([^"']+)["']""")
_PY_FASTAPI_ROUTE_RE = re.compile(
    r"""@\s*[A-Za-z_][A-Za-z0-9_]*\s*\.\s*(get|post|put|patch|delete)\s*\(\s*["']([^"'\s]+)["']""",
    re.IGNORECASE,
)

# Python Flask @app.route('/items', methods=['GET', 'POST'])
_PY_FLASK_ROUTE_RE = re.compile(
    r"""@\s*[A-Za-z_][A-Za-z0-9_]*\s*\.\s*route\s*\(\s*["']([^"'\s]+)["']([^)]*)\)""",
    re.IGNORECASE,
)
_FLASK_METHODS_RE = re.compile(r"""methods\s*=\s*\[([^\]]+)\]""", re.IGNORECASE)

# Go Gin/Echo/Fiber/net/http
_GO_METHOD_RE = re.compile(
    r'\.(GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete)\s*\(\s*"([^"\s]+)"',
)
_GO_HTTP_RE = re.compile(r'Handle(?:Func)?\s*\(\s*"([^"\s]+)"')


def _normalize_path(prefix: str, path: str) -> str:
    p = (path or "").strip()
    if not p.startswith("/"):
        p = "/" + p
    if prefix:
        pref = prefix.strip()
        if not pref.startswith("/"):
            pref = "/" + pref
        pref = pref.rstrip("/")
        if p == "/":
            return pref or "/"
        if not p.startswith(pref + "/") and p != pref:
            p = f"{pref}{p}"
    # Collapse duplicate slashes
    while "//" in p:
        p = p.replace("//", "/")
    return p


def _extract_routes_from_text(content: str, ext: str, rel_path: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []

    if ext in {".js", ".mjs", ".cjs", ".ts"}:
        for m in _NODE_ROUTE_RE.finditer(content):
            method, path = m.group(1).upper(), m.group(2)
            found.append({"method": method, "path": _normalize_path("", path), "file": rel_path})

    elif ext == ".py":
        prefix_match = _FASTAPI_PREFIX_RE.search(content)
        prefix = prefix_match.group(1) if prefix_match else ""

        for m in _PY_FASTAPI_ROUTE_RE.finditer(content):
            method, path = m.group(1).upper(), m.group(2)
            found.append({"method": method, "path": _normalize_path(prefix, path), "file": rel_path})

        for m in _PY_FLASK_ROUTE_RE.finditer(content):
            path, args_rest = m.group(1), m.group(2)
            methods_match = _FLASK_METHODS_RE.search(args_rest or "")
            if methods_match:
                raw_methods = re.findall(r"""["']([A-Za-z]+)["']""", methods_match.group(1))
                methods = [x.upper() for x in raw_methods if x.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}]
            else:
                methods = ["GET"]
            for method in methods or ["GET"]:
                found.append({"method": method, "path": _normalize_path("", path), "file": rel_path})

    elif ext == ".go":
        for m in _GO_METHOD_RE.finditer(content):
            method, path = m.group(1).upper(), m.group(2)
            found.append({"method": method, "path": _normalize_path("", path), "file": rel_path})
        for m in _GO_HTTP_RE.finditer(content):
            found.append({"method": "GET", "path": _normalize_path("", m.group(1)), "file": rel_path})

    return found


def scan_routes(build_path: str) -> list[dict[str, Any]]:
    """Scans a backend project directory for HTTP route definitions."""
    routes: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for root, dirs, files in os.walk(build_path):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]

        for fname in files:
            low = fname.lower()
            if ".test." in low or ".spec." in low or low.startswith("test_"):
                continue
            _, ext = os.path.splitext(low)
            if ext not in _ALLOWED_EXTS:
                continue

            full_path = os.path.join(root, fname)
            try:
                if os.path.getsize(full_path) > _MAX_FILE_BYTES:
                    continue
                with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception:
                continue

            rel_path = os.path.relpath(full_path, build_path).replace("\\", "/")
            for item in _extract_routes_from_text(content, ext, rel_path):
                key = (item["method"], item["path"])
                if key not in seen:
                    seen.add(key)
                    routes.append(item)
                    if len(routes) >= _MAX_ROUTES:
                        return routes

    # Sort cleanly by path then method
    routes.sort(key=lambda r: (r["path"], r["method"]))
    return routes
