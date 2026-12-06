"""
Deploy — AI Assistant Context & Secret Redaction

1. redact(text)            -> masks secrets before anything is sent to Gemini (shared with secret_scanner).
2. select_log_lines(lines) -> picks the useful part of a long build log (pipeline steps + errors + tail).
3. build_project_context() -> assembles project metadata, env var KEY NAMES (never values), logs, scan/rollback state.

Pure functions (select_log_lines, format_*) have no I/O so they can be unit-tested offline.
"""
import re
from secret_scanner import redact  # noqa: F401 — re-exported for routes/ai.py & tests


# ---------------------------------------------------------------------------
# Log selection
# ---------------------------------------------------------------------------

_ERROR_LINE = re.compile(
    r"(error|err!|failed|failure|fatal|traceback|exception|cannot find|not found|no such file|"
    r"exit code|exited with|crash|denied|refused|blocked|timed out|unsupported|warning: app|"
    r"modulenotfound|importerror|syntaxerror|eaddrinuse|econnrefused|enoent|eresolve)",
    re.IGNORECASE,
)

MAX_LOG_CHARS = 8000
BUILD_TAIL_LINES = 60


def select_log_lines(lines: list[str], max_chars: int = MAX_LOG_CHARS) -> list[str]:
    """Keeps every pipeline-step line, every error line (with a little surrounding context),
    and the last BUILD_TAIL_LINES docker build lines. Trims from the middle if still too long."""
    if not lines:
        return []

    keep: set[int] = set()
    build_indexes = []
    for i, line in enumerate(lines):
        is_build = "[BUILD]" in line
        if is_build:
            build_indexes.append(i)
        else:
            keep.add(i)  # pipeline milestones: "Detected: node", "Deploy failed: ...", status changes
        if _ERROR_LINE.search(line):
            keep.update(range(max(0, i - 2), min(len(lines), i + 4)))

    keep.update(build_indexes[-BUILD_TAIL_LINES:])
    selected = [lines[i] for i in sorted(keep)]

    total = sum(len(l) + 1 for l in selected)
    if total <= max_chars:
        return selected

    # Too long: keep the head (what was detected) and as much of the tail (where failures are) as fits
    head = selected[:12]
    head_chars = sum(len(l) + 1 for l in head)
    tail: list[str] = []
    budget = max_chars - head_chars - 60
    for line in reversed(selected[12:]):
        if budget - (len(line) + 1) < 0:
            break
        tail.append(line)
        budget -= len(line) + 1
    tail.reverse()
    omitted = len(selected) - len(head) - len(tail)
    return head + [f"... ({omitted} log lines omitted) ..."] + tail


# ---------------------------------------------------------------------------
# Project context assembly
# ---------------------------------------------------------------------------

def format_project_summary(
    project: dict,
    siblings: list[dict],
    env_keys: list[str],
    app_url: str | None,
    sibling_env_keys: dict[str, list[str]] | None = None,
) -> str:
    lines = [
        "## Project",
        f"- Name: {project.get('name') or 'unnamed'}",
        f"- Type: {project.get('project_type') or 'backend'}",
        f"- Status: {project.get('status')}",
        f"- Detected Runtime: {project.get('detected_runtime') or 'unknown'}",
        f"- Last Deploy Status: {project.get('last_deploy_status') or 'N/A'}",
        f"- Has Rollback Backup: {'yes' if project.get('has_previous_version') else 'no'}",
        f"- GitHub: {project.get('github_url')}",
        f"- Branch: {project.get('branch') or 'main'}",
        f"- Root Directory: {project.get('root_directory') or '/'}",
        f"- Custom Start Command: {project.get('start_command') or '(none — default)'}",
        f"- Public URL: {app_url or '(not assigned yet)'}",
        "",
        "## Environment variable KEYS set on this project (values hidden)",
        ", ".join(sorted(env_keys)) if env_keys else "(none)",
    ]

    if project.get("last_deploy_error"):
        lines += ["", "## Last deploy error summary", str(project["last_deploy_error"])[:1000]]

    warnings = project.get("security_warnings") or []
    if warnings:
        lines += ["", f"## Repo Secret Scan Warnings ({len(warnings)})"]
        for w in warnings[:10]:
            lines.append(
                f"- [{w.get('severity', 'warning').upper()}] {w.get('file')}:{w.get('line')} — {w.get('message')}"
            )

    api_routes = project.get("api_routes") or []
    if api_routes:
        lines += ["", f"## Discovered backend routes ({len(api_routes)})"]
        for r in api_routes[:15]:
            lines.append(f"- {r.get('method')} {r.get('path')}")

    if siblings:
        lines += ["", "## Other projects from the same repo"]
        for s in siblings:
            s_keys = (sibling_env_keys or {}).get(s["id"], [])
            keys_str = ", ".join(sorted(s_keys)) if s_keys else "(none)"
            lines.append(
                f"- {s.get('name')} ({s.get('project_type') or 'backend'}), status {s.get('status')}, "
                f"subdomain {s.get('subdomain')}, env keys: {keys_str}"
            )
    return "\n".join(lines)


def build_project_context(project: dict, user_projects: list[dict]) -> str:
    """Collects live data for one project. Caller must already have verified ownership.
    Does blocking I/O (Supabase, Docker) — run it in a thread from async code."""
    import config
    from database import supabase

    project_id = project["id"]

    # Env var key names only — values are never read here
    env_keys: list[str] = []
    try:
        res = supabase.table("env_vars").select("key_name").eq("project_id", project_id).execute()
        env_keys = [r["key_name"] for r in (res.data or [])]
    except Exception:
        pass

    siblings = [p for p in user_projects
                if p["id"] != project_id and p.get("github_url") == project.get("github_url")]

    sibling_env_keys: dict[str, list[str]] = {}
    for s in siblings:
        try:
            s_res = supabase.table("env_vars").select("key_name").eq("project_id", s["id"]).execute()
            sibling_env_keys[s["id"]] = [r["key_name"] for r in (s_res.data or [])]
        except Exception:
            sibling_env_keys[s["id"]] = []

    app_url = None
    if project.get("subdomain") and config.DOMAIN_NAME:
        app_url = f"https://{project['subdomain']}.{config.DOMAIN_NAME}"

    parts = [format_project_summary(project, siblings, env_keys, app_url, sibling_env_keys=sibling_env_keys)]

    # Build logs (latest deploy only — the builder clears old logs at the start of each build)
    try:
        res = supabase.table("deploy_logs").select("log_text").eq(
            "project_id", project_id
        ).order("created_at", desc=False).execute()
        build_lines = [r["log_text"] for r in (res.data or []) if r.get("log_text")]
        if build_lines:
            selected = select_log_lines(build_lines)
            parts.append(f"## Latest deploy log ({len(build_lines)} lines total, filtered)\n" + "\n".join(selected))
        else:
            parts.append("## Latest deploy log\n(no build logs yet)")
    except Exception as e:
        parts.append(f"## Latest deploy log\n(could not load: {e})")

    # Runtime logs from the container, if it exists
    try:
        import docker
        container = docker.from_env().containers.get(f"deploy-{project_id[:8]}")
        runtime = container.logs(tail=50).decode("utf-8", errors="replace").strip()
        if runtime:
            parts.append(f"## Container runtime logs (last 50 lines, container status: {container.status})\n{runtime[-4000:]}")
    except Exception:
        pass  # No container (failed build / never deployed)

    context, _ = redact("\n\n".join(parts))
    return context
