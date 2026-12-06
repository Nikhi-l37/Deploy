"""
Deploy — Projects Router
Manages user project listings, updating configuration (name, rootDir, startCmd),
restarting containers, and full project deletion with resource cleanup.
"""
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Dict, Literal, Optional
import docker
import httpx
import json
import time
import os
import re
import shutil
import subprocess
import tempfile
import stat
import asyncio
import redis
import config
from database import supabase
from auth import get_current_user, get_user_id_from_supabase
from secret_scanner import scan_repo
from git_utils import sanitize_branch_name

router = APIRouter(prefix="/projects", tags=["Projects"])
redis_client = redis.Redis.from_url(config.REDIS_URL, decode_responses=True)
docker_client = docker.from_env()

_GITHUB_URL_RE = re.compile(r"^https?://(www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


class RepoScanRequest(BaseModel):
    github_url: str
    project_type: Optional[str] = "backend"
    branch: Optional[str] = None


class ProjectSettingsUpdate(BaseModel):
    name: Optional[str] = None
    root_directory: Optional[str] = None
    start_command: Optional[str] = None
    branch: Optional[str] = None


class EndpointTestRequest(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"] = "GET"
    path: str = "/"
    headers: Dict[str, str] = {}
    body: Optional[str] = None


def _force_remove_readonly(func, path, excinfo):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _scan_github_repo_sync(github_url: str, project_type: str | None, branch: str | None = None) -> dict:
    """Shallow-clones a public GitHub repo into a temp directory, scans for secrets, and cleans up."""
    tmp_dir = tempfile.mkdtemp(prefix="deployly_scan_")
    try:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        clone_cmd = ["git", "clone", "--depth", "1"]
        if branch:
            clone_cmd.extend(["-b", branch])
        clone_cmd.extend(["--", github_url, tmp_dir])

        res = subprocess.run(
            clone_cmd,
            capture_output=True,
            text=True,
            timeout=45,
            env=env,
        )
        # If user kept default "main" on a legacy "master" repo, fall back to remote HEAD once
        if res.returncode != 0 and branch == "main":
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir, onerror=_force_remove_readonly)
            os.makedirs(tmp_dir, exist_ok=True)
            res = subprocess.run(
                ["git", "clone", "--depth", "1", "--", github_url, tmp_dir],
                capture_output=True,
                text=True,
                timeout=45,
                env=env,
            )
        if res.returncode != 0:
            err = (res.stderr or "").strip()
            if "remote branch" in err.lower() and branch:
                raise HTTPException(
                    status_code=400,
                    detail=f"Branch '{branch}' was not found in this repository.",
                )
            if "not found" in err.lower() or "could not read username" in err.lower() or "repository" in err.lower():
                raise HTTPException(
                    status_code=400,
                    detail="Could not access repository. Make sure it exists and is public.",
                )
            raise HTTPException(status_code=400, detail=f"Failed to clone repository for scan: {err[:200]}")

        return scan_repo(tmp_dir, project_type=project_type)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Repository scan timed out (repository may be too large).")
    finally:
        if os.path.exists(tmp_dir):
            shutil.rmtree(tmp_dir, onerror=_force_remove_readonly)


@router.post("/scan-repo")
async def scan_repository_secrets(payload: RepoScanRequest, request: Request):
    """Pre-deploy check: scans a public GitHub repo for .env files and hardcoded secrets."""
    user = await get_current_user(request)
    user_id = await get_user_id_from_supabase(user)

    raw_url = (payload.github_url or "").strip()
    match = _GITHUB_URL_RE.match(raw_url)
    if not match:
        raise HTTPException(status_code=400, detail="Please provide a valid public GitHub repository URL.")

    # Validate optional branch name
    clean_branch = None
    if payload.branch and payload.branch.strip():
        try:
            clean_branch = sanitize_branch_name(payload.branch)
        except ValueError as branch_err:
            raise HTTPException(status_code=400, detail=str(branch_err))

    # Normalize to clean https URL
    clean_url = f"https://github.com/{match.group(2)}/{match.group(3)}"

    # Per-user Redis rate limit (15 scans / min)
    rate_key = f"scan_rate:{user_id}:{int(time.time() // 60)}"
    try:
        count = redis_client.incr(rate_key)
        redis_client.expire(rate_key, 70)
        if count > 15:
            raise HTTPException(status_code=429, detail="Too many repo scans. Please wait a minute and try again.")
    except HTTPException:
        raise
    except Exception:
        pass

    result = await asyncio.to_thread(_scan_github_repo_sync, clean_url, payload.project_type, clean_branch)
    return {"status": "success", **result}

@router.get("")
async def get_projects(request: Request):
    """Fetch all projects belonging to the authenticated user."""
    try:
        user = await get_current_user(request)
        user_id = await get_user_id_from_supabase(user)
        
        res = supabase.table("projects").select("*").eq(
            "user_id", user_id
        ).order("created_at", desc=True).execute()
        
        return {"status": "success", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        return {"status": "error", "message": str(e)}

@router.patch("/{project_id}")
async def update_project_settings(project_id: str, payload: ProjectSettingsUpdate, request: Request):
    """Update project settings (name, root_directory, start_command)."""
    try:
        user = await get_current_user(request)
        user_id = await get_user_id_from_supabase(user)
        
        project_check = supabase.table("projects").select("*").eq("id", project_id).execute()
        if not project_check.data or project_check.data[0].get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Access denied")
            
        update_data = {}
        if payload.name is not None:
            update_data["name"] = payload.name.strip()
        if payload.root_directory is not None:
            update_data["root_directory"] = payload.root_directory.strip() or "/"
        if payload.start_command is not None:
            update_data["start_command"] = payload.start_command.strip()
        if payload.branch is not None:
            try:
                update_data["branch"] = sanitize_branch_name(payload.branch, default="main")
            except ValueError as branch_err:
                raise HTTPException(status_code=400, detail=str(branch_err))
            
        if update_data:
            supabase.table("projects").update(update_data).eq("id", project_id).execute()
            
        return {"status": "success", "message": "Project settings updated"}
    except HTTPException:
        raise
    except Exception as e:
        return {"status": "error", "message": str(e)}

@router.post("/{project_id}/restart")
async def restart_project(project_id: str, request: Request):
    """Restart a container (~2s) without a full image rebuild."""
    try:
        user = await get_current_user(request)
        user_id = await get_user_id_from_supabase(user)
        
        res = supabase.table("projects").select("*").eq("id", project_id).execute()
        if not res.data or res.data[0].get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Access denied")
            
        client = docker_client
        container_name = f"deploy-{project_id[:8]}"
        
        try:
            container = client.containers.get(container_name)
            container.update(restart_policy={"Name": "unless-stopped"})
            container.restart(timeout=5)
            await asyncio.sleep(2)
            container.reload()
            
            if container.status == "running":
                supabase.table("projects").update({"status": "RUNNING"}).eq("id", project_id).execute()
                redis_client.set(f"last_active:{project_id}", time.time())
                return {"status": "success", "message": "Container restarted successfully!"}
            else:
                supabase.table("projects").update({"status": "FAILED"}).eq("id", project_id).execute()
                raise HTTPException(status_code=500, detail="Container failed to restart")
        except docker.errors.NotFound:
            raise HTTPException(status_code=404, detail="Container not found. Try redeploying instead.")
            
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _rollback_project_sync(project: dict) -> dict:
    """Restores the :previous backup Docker image to :latest and starts it."""
    import builder
    import nginx_config

    project_id = project["id"]
    safe_name = f"deploy-{project_id[:8]}"
    latest_image = f"{safe_name}:latest"
    previous_image = f"{safe_name}:previous"

    try:
        prev_img = docker_client.images.get(previous_image)
    except docker.errors.ImageNotFound:
        raise HTTPException(status_code=404, detail="No previous working version available to roll back to.")

    current_img_id = None
    try:
        current_img_id = docker_client.images.get(latest_image).id
    except Exception:
        pass

    prev_img_id = prev_img.id
    prev_img.tag(safe_name, "latest")
    try:
        docker_client.images.remove(previous_image)
    except Exception:
        pass
    if current_img_id and current_img_id != prev_img_id:
        try:
            docker_client.images.remove(current_img_id, force=True)
        except Exception:
            pass

    port = project.get("port")
    if port:
        port_check = supabase.table("port_registry").select("project_id").eq("port", port).execute()
        if not port_check.data or port_check.data[0].get("project_id") != project_id:
            port = builder.get_free_port(project_id)
    else:
        port = builder.get_free_port(project_id)

    container = builder.start_container_from_image(project=project, image_name=latest_image, port=port)
    time.sleep(2)
    container.reload()

    if container.status != "running":
        supabase.table("projects").update({"status": "FAILED", "has_previous_version": False}).eq("id", project_id).execute()
        raise HTTPException(status_code=500, detail="Previous version failed to start.")

    supabase.table("projects").update({
        "status": "RUNNING",
        "container_id": container.id,
        "port": port,
        "has_previous_version": False,
        "last_deploy_status": "MANUAL_ROLLED_BACK",
        "last_deploy_error": None,
    }).eq("id", project_id).execute()
    redis_client.set(f"last_active:{project_id}", time.time())
    builder.push_log(project_id, "🔄 Manually rolled back to previous working version.")

    try:
        nginx_config.generate_nginx_config()
    except Exception:
        pass

    return {"status": "success", "message": "Rolled back to previous working version!"}


@router.post("/{project_id}/rollback")
async def rollback_project(project_id: str, request: Request):
    """Instantly roll back a project to its previous working Docker image."""
    user = await get_current_user(request)
    user_id = await get_user_id_from_supabase(user)

    res = supabase.table("projects").select("*").eq("id", project_id).execute()
    if not res.data or res.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Access denied")

    return await asyncio.to_thread(_rollback_project_sync, res.data[0])


@router.post("/{project_id}/test-endpoint")
async def test_project_endpoint(project_id: str, payload: EndpointTestRequest, request: Request):
    """Built-in Backend API Tester: proxies a test request directly to the user's container."""
    user = await get_current_user(request)
    user_id = await get_user_id_from_supabase(user)

    res = supabase.table("projects").select("*").eq("id", project_id).execute()
    if not res.data or res.data[0].get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Access denied")

    project = res.data[0]
    status = project.get("status")
    port = project.get("port")

    if not port or status not in ("RUNNING", "SLEEPING"):
        raise HTTPException(
            status_code=400,
            detail=f"App is currently {status or 'not running'}. It must be RUNNING or SLEEPING to test endpoints.",
        )

    woke_from_sleep = False
    if status == "SLEEPING":
        from routes.gateway import gateway
        await gateway(project_id)
        woke_from_sleep = True
        await asyncio.sleep(0.5)

    clean_path = (payload.path or "/").strip().lstrip("/")
    path_only = clean_path.split("?", 1)[0]
    if "://" in path_only or clean_path.startswith("@"):
        raise HTTPException(status_code=400, detail="Invalid endpoint path.")

    target_url = f"http://127.0.0.1:{port}/{clean_path}"

    req_headers = {
        k: v for k, v in (payload.headers or {}).items()
        if k.strip() and k.lower() not in {"host", "content-length"}
    }
    raw_body = payload.body
    if raw_body is not None and raw_body != "" and "content-type" not in {k.lower() for k in req_headers}:
        req_headers["Content-Type"] = "application/json"

    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.request(
                method=payload.method,
                url=target_url,
                headers=req_headers,
                content=raw_body.encode("utf-8") if raw_body is not None and payload.method not in ("GET", "HEAD") else None,
                follow_redirects=False,
            )
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Request timed out after 15s waiting for your backend.")
    except httpx.ConnectError:
        raise HTTPException(status_code=502, detail="Could not connect to container port. Make sure your app listens on 0.0.0.0 and PORT.")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Request failed: {str(e)}")

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    try:
        redis_client.set(f"last_active:{project_id}", time.time())
    except Exception:
        pass

    text_body = resp.text[:100000]
    formatted_body = text_body
    is_json = False
    try:
        parsed = json.loads(text_body)
        formatted_body = json.dumps(parsed, indent=2)
        is_json = True
    except Exception:
        pass

    return {
        "status": "success",
        "status_code": resp.status_code,
        "reason": resp.reason_phrase,
        "elapsed_ms": elapsed_ms,
        "woke_from_sleep": woke_from_sleep,
        "headers": dict(resp.headers),
        "body": formatted_body,
        "is_json": is_json,
    }


@router.delete("/{project_id}")
async def delete_project(project_id: str, request: Request):
    """Delete a project: verify ownership, stop & remove container, free port, clean up DB."""
    try:
        user = await get_current_user(request)
        user_id = await get_user_id_from_supabase(user)
        
        res = supabase.table("projects").select("*").eq("id", project_id).execute()
        if not res.data:
            return {"status": "error", "message": "Project not found"}
        
        project = res.data[0]
        if project.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="You don't own this project")
        
        # 1. Stop and remove Docker container
        try:
            client = docker_client
            container_name = f"deploy-{project_id[:8]}"
            try:
                container = client.containers.get(container_name)
                container.stop(timeout=1)
                container.remove(force=True)
            except Exception:
                pass
        except Exception:
            pass
        
        # 2. Free port registry
        supabase.table("port_registry").update({
            "project_id": None,
            "in_use": False
        }).eq("project_id", project_id).execute()
        
        # 3. Clean up DB records
        supabase.table("env_vars").delete().eq("project_id", project_id).execute()
        supabase.table("deploy_logs").delete().eq("project_id", project_id).execute()
        
        # 4. Clean up cloned repo on disk
        repo_path = os.path.join(tempfile.gettempdir(), "deployly", f"deploy-{project_id[:8]}")
        if os.path.exists(repo_path):
            shutil.rmtree(repo_path, onerror=_force_remove_readonly)
            
        # 5. Remove Docker images (latest, previous backup, candidate)
        for tag in ("latest", "previous", "candidate"):
            try:
                docker_client.images.remove(f"deploy-{project_id[:8]}:{tag}", force=True)
            except Exception:
                pass
            
        # 6. Delete project record
        supabase.table("projects").delete().eq("id", project_id).execute()
        
        # 7. Clean up Redis
        redis_client.delete(f"last_active:{project_id}")
        redis_client.delete(f"last_bytes:{project_id}")
        
        # 8. Regenerate Nginx config to remove stale routing rules
        try:
            import nginx_config
            nginx_config.generate_nginx_config()
        except Exception:
            pass
        
        return {"status": "success", "message": "Project deleted successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        return {"status": "error", "message": str(e)}
