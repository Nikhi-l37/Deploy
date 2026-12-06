"""
Deploy — Backend Route Scanner
Extracts HTTP endpoints from Node.js (Express/Fastify/Hono/Koa), Python (FastAPI/Flask),
and Go projects, including resolving Express app.use() router mounts and ignoring comments.
"""
import os
import re
from typing import Any

_SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build",
    ".next", "coverage", "vendor", ".cache", "target", "tests", "test", "__tests__",
}

_ALLOWED_EXTS = {".js", ".mjs", ".cjs", ".ts", ".py", ".go"}
_JS_EXTS = {".js", ".mjs", ".cjs", ".ts"}
_MAX_FILE_BYTES = 256 * 1024
_MAX_ROUTES = 80

# Strip JS/TS/Go comments while preserving quoted strings (so URLs like 'https://...' stay intact)
_JS_COMMENT_OR_STR_RE = re.compile(
    r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|/\*[\s\S]*?\*/|//[^\r\n]*""",
)
_PY_COMMENT_OR_STR_RE = re.compile(
    r"""('''[\s\S]*?'''|\"\"\"[\s\S]*?\"\"\"|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|#[^\r\n]*""",
)

# Node: app.get('/users', ...) / router.post("/login", ...)
_NODE_ROUTE_RE = re.compile(
    r"""\b(?:app|router|fastify|server|api|v1|r)\s*\.\s*(get|post|put|patch|delete)\s*\(\s*["'`]([^"'`\s]+)["'`]""",
    re.IGNORECASE,
)

# Node imports/requires:
#   const auth = require('./auth')
#   import auth from './auth'
_NODE_REQUIRE_RE = re.compile(
    r"""(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*require\s*\(\s*["']([^"']+)["']\s*\)""",
)
_NODE_IMPORT_RE = re.compile(
    r"""import\s+([A-Za-z_$][A-Za-z0-9_$]*)\s+from\s+["']([^"']+)["']""",
)

# Node mounts:
#   app.use('/api/sellers', require('./auth'))
#   app.use('/api/sellers', authRoutes)
#   app.use('/api/v1', authMiddleware, userRouter)
_NODE_USE_CALL_RE = re.compile(
    r"""\b(?:app|router|api|v1|server)\s*\.\s*use\s*\(\s*["'`]([^"'`\s]+)["'`]\s*,((?:[^()]+|\([^()]*\))+)\)""",
)
_INLINE_REQUIRE_RE = re.compile(r"""require\s*\(\s*["']([^"']+)["']\s*\)""")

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


def _strip_comments(content: str, ext: str) -> str:
    if ext == ".py":
        return _PY_COMMENT_OR_STR_RE.sub(lambda m: m.group(1) if m.group(1) else " ", content)
    return _JS_COMMENT_OR_STR_RE.sub(lambda m: m.group(1) if m.group(1) else " ", content)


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
            p = pref or "/"
        elif not p.startswith(pref + "/") and p != pref:
            p = f"{pref}{p}"
    while "//" in p:
        p = p.replace("//", "/")
    if len(p) > 1 and p.endswith("/"):
        p = p.rstrip("/")
    return p


def _resolve_js_module(from_file_abs: str, spec: str, known_files: set[str], build_path: str) -> str | None:
    """Resolves a relative JS/TS import/require specifier to a relative path in known_files."""
    if not spec.startswith("."):
        return None
    base_dir = os.path.dirname(from_file_abs)
    raw_target = os.path.normpath(os.path.join(base_dir, spec))
    candidates = [raw_target]
    for ext in (".js", ".ts", ".mjs", ".cjs"):
        candidates.append(raw_target + ext)
        candidates.append(os.path.join(raw_target, "index" + ext))

    for cand in candidates:
        rel = os.path.relpath(cand, build_path).replace("\\", "/")
        if rel in known_files:
            return rel
    return None


def _collect_js_mounts(
    js_files: dict[str, str],
    build_path: str,
) -> dict[str, list[str]]:
    """
    Parses Express-style .use('/prefix', require('./x') | importedVar) mounts across JS/TS files
    and returns {target_rel_path: [resolved_mount_prefix, ...]}.
    """
    known = set(js_files.keys())
    # edges: source_rel -> list[(prefix, target_rel)]
    edges: dict[str, list[tuple[str, str]]] = {}

    for rel_path, content in js_files.items():
        abs_file = os.path.join(build_path, rel_path)
        var_to_target: dict[str, str] = {}

        for m in _NODE_REQUIRE_RE.finditer(content):
            resolved = _resolve_js_module(abs_file, m.group(2), known, build_path)
            if resolved:
                var_to_target[m.group(1)] = resolved
        for m in _NODE_IMPORT_RE.finditer(content):
            resolved = _resolve_js_module(abs_file, m.group(2), known, build_path)
            if resolved:
                var_to_target[m.group(1)] = resolved

        for m in _NODE_USE_CALL_RE.finditer(content):
            prefix = m.group(1)
            args_str = m.group(2)

            # Inline require('./shop')
            req_match = _INLINE_REQUIRE_RE.search(args_str)
            if req_match:
                resolved = _resolve_js_module(abs_file, req_match.group(1), known, build_path)
                if resolved:
                    edges.setdefault(rel_path, []).append((prefix, resolved))
                    continue

            # Imported/required variable name (last identifier in args list is usually the router)
            tokens = re.findall(r"\b([A-Za-z_$][A-Za-z0-9_$]*)\b", args_str)
            for tok in reversed(tokens):
                if tok in var_to_target:
                    edges.setdefault(rel_path, []).append((prefix, var_to_target[tok]))
                    break

    # BFS from root files (those not mounted by another file) to accumulate chained prefixes
    mounted_targets = {tgt for edge_list in edges.values() for _, tgt in edge_list}
    roots = [f for f in edges if f not in mounted_targets] or list(edges.keys())

    prefixes_for: dict[str, list[str]] = {}
    queue: list[tuple[str, str]] = [(r, "") for r in roots]
    visited: set[tuple[str, str]] = set()

    while queue:
        curr, curr_prefix = queue.pop(0)
        for edge_prefix, target in edges.get(curr, []):
            combined = _normalize_path(curr_prefix, edge_prefix)
            state = (target, combined)
            if state in visited:
                continue
            visited.add(state)
            prefixes_for.setdefault(target, [])
            if combined not in prefixes_for[target]:
                prefixes_for[target].append(combined)
            queue.append((target, combined))

    return prefixes_for


def _extract_routes_from_text(
    content: str,
    ext: str,
    rel_path: str,
    js_prefixes: list[str] | None = None,
) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []

    if ext in _JS_EXTS:
        prefixes = js_prefixes if js_prefixes else [""]
        for m in _NODE_ROUTE_RE.finditer(content):
            method, path = m.group(1).upper(), m.group(2)
            for pref in prefixes:
                found.append({"method": method, "path": _normalize_path(pref, path), "file": rel_path})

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
    file_contents: dict[str, tuple[str, str]] = {}
    js_files: dict[str, str] = {}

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
                    raw = f.read()
            except Exception:
                continue

            cleaned = _strip_comments(raw, ext)
            rel_path = os.path.relpath(full_path, build_path).replace("\\", "/")
            file_contents[rel_path] = (ext, cleaned)
            if ext in _JS_EXTS:
                js_files[rel_path] = cleaned

    js_mounts = _collect_js_mounts(js_files, build_path)

    routes: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for rel_path, (ext, cleaned) in file_contents.items():
        prefixes = js_mounts.get(rel_path) if ext in _JS_EXTS else None
        for item in _extract_routes_from_text(cleaned, ext, rel_path, js_prefixes=prefixes):
            key = (item["method"], item["path"])
            if key not in seen:
                seen.add(key)
                routes.append(item)
                if len(routes) >= _MAX_ROUTES:
                    routes.sort(key=lambda r: (r["path"], r["method"]))
                    return routes

    routes.sort(key=lambda r: (r["path"], r["method"]))
    return routes
