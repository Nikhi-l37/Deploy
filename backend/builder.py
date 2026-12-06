"""
Deploy — Builder Worker
Pulls projects from the Redis queue one at a time and runs the full deploy pipeline:
clone -> detect language -> decrypt secrets -> build docker -> run docker -> check health
"""
import time
import os
import shutil
import redis
import docker
import requests
import subprocess
from cryptography.fernet import Fernet
import threading
import config
from database import supabase
from detectors import detect_language, detect_framework
from dockerfile_gen import generate_dockerfile
from secret_scanner import scan_repo
from route_scanner import scan_routes
from git_utils import sanitize_branch_name

shutdown_event = threading.Event()

# Initialize services
redis_client = redis.Redis.from_url(config.REDIS_URL, decode_responses=True)
docker_client = docker.from_env()
fernet = Fernet(config.FERNET_KEY)

def push_log(project_id: str, message: str):
    """Sends log messages to Redis pub/sub (for live UI) and saves to DB."""
    # Sanitize message for Windows console compatibility
    safe_message = message.encode('ascii', 'replace').decode('ascii')
    
    channel = f"logs:{project_id}"
    log_msg = f"[{time.strftime('%H:%M:%S')}] {safe_message}"
    print(log_msg)
    
    # 1. Publish to live websocket listeners with retry on Windows socket block
    try:
        redis_client.publish(channel, log_msg)
    except Exception:
        try:
            time.sleep(0.02)
            redis_client.publish(channel, log_msg)
        except Exception:
            pass
    
    # 2. Append to permanent logs in DB with retry
    try:
        supabase.table("deploy_logs").insert({
            "project_id": project_id,
            "log_text": log_msg
        }).execute()
    except Exception:
        try:
            time.sleep(0.02)
            supabase.table("deploy_logs").insert({
                "project_id": project_id,
                "log_text": log_msg
            }).execute()
        except Exception:
            pass

def update_status(project_id: str, status: str, extra_data: dict = None):
    """Updates the project status in Supabase."""
    payload = {"status": status}
    if extra_data:
        payload.update(extra_data)
    supabase.table("projects").update(payload).eq("id", project_id).execute()
    push_log(project_id, f"==> Status updated to {status}")


def _safe_project_update(project_id: str, payload: dict):
    """Updates optional project metadata columns safely without breaking builds if schema lags."""
    try:
        supabase.table("projects").update(payload).eq("id", project_id).execute()
    except Exception as e:
        print(f"[Builder] Optional project update warning ({list(payload.keys())}): {e}")

def get_free_port(project_id: str) -> int:
    """Finds a free port and assigns it to the project, using a Redis lock to prevent race conditions."""
    import socket
    lock = redis_client.lock("lock:port_allocation", timeout=10)
    if not lock.acquire(blocking=True, blocking_timeout=5):
        raise Exception("Could not acquire port allocation lock. Try again.")
    try:
        res = supabase.table("port_registry").select("port").eq("in_use", False).order("port").execute()
        if not res.data:
            raise Exception("No free ports available on the platform.")
        
        for row in res.data:
            port = row["port"]
            # Verify the port is ACTUALLY free on the host (no zombie container)
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(1)
                result = sock.connect_ex(('127.0.0.1', port))
                sock.close()
                if result == 0:
                    # Port is occupied by something — try to kill the zombie container
                    try:
                        for c in docker_client.containers.list(all=True):
                            if not c.name.startswith("deploy-"):
                                continue  # Never kill non-deploy containers (Redis, Postgres, etc.)
                            port_bindings = c.attrs.get("HostConfig", {}).get("PortBindings", {}) or {}
                            for bindings in port_bindings.values():
                                if bindings and any(b.get("HostPort") == str(port) for b in bindings):
                                    print(f"[Port] Removing zombie container {c.name} on port {port}")
                                    c.stop(timeout=1)
                                    c.remove(force=True)
                    except Exception:
                        pass
                    # Re-check if we freed it
                    sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    sock2.settimeout(1)
                    result2 = sock2.connect_ex(('127.0.0.1', port))
                    sock2.close()
                    if result2 == 0:
                        continue  # Still occupied, skip this port
            except Exception:
                pass
            
            # Port is free — assign it
            supabase.table("port_registry").update({"in_use": True, "project_id": project_id}).eq("port", port).execute()
            return port
        
        raise Exception("All ports are occupied. Try deleting unused projects.")
    finally:
        lock.release()

def decrypt_env_vars(project_id: str) -> dict:
    """Fetches and decrypts environment variables for the project."""
    res = supabase.table("env_vars").select("*").eq("project_id", project_id).execute()
    env_dict = {}
    for ev in res.data:
        decrypted = fernet.decrypt(ev["value_enc"].encode()).decode()
        env_dict[ev["key_name"]] = decrypted
    return env_dict

def force_remove_readonly(func, path, excinfo):
    """Helper to unlock read-only files on Windows so shutil.rmtree can delete .git folders."""
    import stat
    os.chmod(path, stat.S_IWRITE)
    func(path)


# =============================================================================
# HEAVY PACKAGE DETECTION — Block ML/AI packages that crash small servers
# =============================================================================

# Packages that require too much RAM/disk for free tier (t3.large = 8GB RAM)
BLOCKED_PACKAGES = {
    # Python heavy packages
    "torch": "PyTorch (~555MB download, 1-2GB RAM)",
    "tensorflow": "TensorFlow (~500MB download, 1-2GB RAM)",
    "tensorflow-gpu": "TensorFlow GPU (~500MB download, needs GPU)",
    "keras": "Keras (requires TensorFlow backend)",
    "paddlepaddle": "PaddlePaddle (~400MB download, 1-2GB RAM)",
    "jax": "JAX (~300MB download, high RAM usage)",
    "jaxlib": "JAX Library (~300MB download)",
    "mxnet": "Apache MXNet (~500MB download)",
    "caffe": "Caffe (requires GPU, 1-2GB RAM)",
    "detectron2": "Detectron2 (requires PyTorch + GPU)",
    "mmdet": "MMDetection (requires PyTorch, 2GB+ RAM)",
    "ultralytics": "YOLOv8/Ultralytics (requires PyTorch, 1GB+ RAM)",
    "easyocr": "EasyOCR (requires PyTorch, 1-2GB RAM)",
    "paddleocr": "PaddleOCR (requires PaddlePaddle, 1GB+ RAM)",
    "transformers": "HuggingFace Transformers (requires PyTorch/TF, 1GB+ RAM)",
    "diffusers": "HuggingFace Diffusers (requires PyTorch, 4GB+ RAM)",
    "langchain": "LangChain (can require heavy ML backends)",
    "spacy": "spaCy (NLP models can be 500MB+)",
    "allennlp": "AllenNLP (requires PyTorch, 1GB+ RAM)",
    "fairseq": "Fairseq (requires PyTorch, 1GB+ RAM)",
    "sentence-transformers": "Sentence Transformers (requires PyTorch, 1GB+ RAM)",
    "xgboost": "XGBoost (~200MB, high memory usage)",
    "lightgbm": "LightGBM (~200MB, high memory usage)",
    "catboost": "CatBoost (~300MB, high memory usage)",
    # Node.js heavy packages
    "puppeteer": "Puppeteer (downloads Chromium ~300MB)",
    "playwright": "Playwright (downloads browsers ~500MB)",
}

def _check_heavy_packages(project_id: str, build_path: str):
    """Scans dependency files for packages that are too heavy for the free tier.
    Fails the build early with a clear message instead of wasting 10 minutes building."""
    
    found_heavy = []
    
    # Check Python requirements.txt
    req_path = os.path.join(build_path, "requirements.txt")
    if os.path.exists(req_path):
        try:
            with open(req_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip().lower()
                    if not line or line.startswith("#") or line.startswith("-"):
                        continue
                    # Extract package name (before ==, >=, <=, ~=, [, etc.)
                    pkg_name = line.split("==")[0].split(">=")[0].split("<=")[0].split("~=")[0].split("[")[0].split("<")[0].split(">")[0].strip()
                    # Normalize underscores/hyphens
                    pkg_normalized = pkg_name.replace("-", "_").replace(".", "_")
                    for blocked, reason in BLOCKED_PACKAGES.items():
                        if pkg_normalized == blocked.replace("-", "_"):
                            found_heavy.append(f"  - {pkg_name}: {reason}")
                            break
        except Exception:
            pass
    
    # Check Node.js package.json
    pkg_json_path = os.path.join(build_path, "package.json")
    if os.path.exists(pkg_json_path):
        try:
            import json
            with open(pkg_json_path, "r", encoding="utf-8") as f:
                pkg_data = json.load(f)
            all_deps = {}
            all_deps.update(pkg_data.get("dependencies", {}))
            all_deps.update(pkg_data.get("devDependencies", {}))
            for dep_name in all_deps:
                dep_normalized = dep_name.lower().replace("-", "_")
                for blocked, reason in BLOCKED_PACKAGES.items():
                    if dep_normalized == blocked.replace("-", "_"):
                        found_heavy.append(f"  - {dep_name}: {reason}")
                        break
        except Exception:
            pass
    
    if found_heavy:
        heavy_list = "\n".join(found_heavy)
        push_log(project_id, f"BLOCKED: Heavy packages detected that exceed free tier limits:")
        push_log(project_id, heavy_list)
        push_log(project_id, "Free tier supports: Node.js (Express, Fastify), Python (Flask, FastAPI), Go, and static sites.")
        push_log(project_id, "ML/AI projects require dedicated GPU servers. Consider using Google Colab, AWS SageMaker, or a paid tier.")
        raise Exception(
            f"Deploy blocked: Your project uses packages that require more resources than the free tier provides:\n{heavy_list}\n"
            "Remove these packages or upgrade to a higher tier."
        )


# =============================================================================
# ENTRYPOINT.SH — Frontend Nginx with smart API proxy (for fullstack)
# GET requests → SPA (index.html)
# POST/PUT/DELETE/PATCH → proxy to backend (API calls)
# =============================================================================

FRONTEND_ENTRYPOINT = """#!/bin/sh
cat > /etc/nginx/conf.d/default.conf << 'NGINX'
server {
    listen 8080;
    root /usr/share/nginx/html;

    # Hashed assets — cache forever
    location /assets/ {
        expires 1y;
        add_header Cache-Control "public, immutable";
    }

    # SPA catch-all — never cache index.html (ports get reused by different projects)
    location / {
        try_files $uri $uri/ /index.html;
        add_header Cache-Control "no-cache, no-store, must-revalidate";
        add_header Pragma "no-cache";
    }
}
NGINX
exec nginx -g "daemon off;"
"""


# =============================================================================
# DEPLOY PIPELINE — The main build & run orchestrator
# =============================================================================

def _detect_container_port(env_vars: dict, image_name: str, dockerfile_path: str = None, push_log_fn=None) -> str:
    """Determines internal container port: user PORT env var > Dockerfile EXPOSE > image ExposedPorts > 8080."""
    user_set_port = "PORT" in env_vars
    if not user_set_port:
        env_vars["PORT"] = "8080"

    container_port = env_vars["PORT"]

    # 1. Check Dockerfile EXPOSE when building from source
    if dockerfile_path and os.path.exists(dockerfile_path):
        try:
            with open(dockerfile_path) as df:
                for line in df:
                    line = line.strip()
                    if line.upper().startswith("EXPOSE"):
                        parts = line.split()
                        exposed = parts[1].split("/")[0] if len(parts) > 1 else None
                        if exposed and exposed.isdigit():
                            if not user_set_port:
                                container_port = exposed
                                env_vars["PORT"] = exposed
                                if push_log_fn:
                                    push_log_fn(f"Detected EXPOSE {container_port} from Dockerfile")
                            else:
                                if push_log_fn:
                                    push_log_fn(f"Dockerfile EXPOSE {exposed} ignored (user PORT={container_port} takes priority)")
                            return container_port
        except Exception:
            pass

    # 2. Fallback: inspect image metadata ExposedPorts (for rollbacks / wakes without Dockerfile on disk)
    if not user_set_port:
        try:
            img = docker_client.images.get(image_name)
            exposed_ports = (img.attrs.get("Config") or {}).get("ExposedPorts") or {}
            for key in exposed_ports:
                p_str = str(key).split("/")[0]
                if p_str.isdigit():
                    container_port = p_str
                    env_vars["PORT"] = p_str
                    return container_port
        except Exception:
            pass

    return container_port


def start_container_from_image(project: dict, image_name: str, port: int, env_vars: dict = None, dockerfile_path: str = None, push_log_fn=None):
    """Stops any existing container for project and starts a new one from image_name."""
    project_id = project["id"]
    safe_name = f"deploy-{project_id[:8]}"
    if env_vars is None:
        env_vars = decrypt_env_vars(project_id)

    # Stop & remove existing container if present
    try:
        old_container = docker_client.containers.get(safe_name)
        if push_log_fn:
            push_log_fn("Stopping old version...")
        old_container.stop(timeout=2)
        old_container.remove(force=True)
    except docker.errors.NotFound:
        pass
    except Exception:
        pass

    container_port = _detect_container_port(env_vars, image_name, dockerfile_path=dockerfile_path, push_log_fn=push_log_fn)

    try:
        docker_client.networks.get(config.DOCKER_NETWORK)
    except docker.errors.NotFound:
        docker_client.networks.create(config.DOCKER_NETWORK, driver="bridge")
        if push_log_fn:
            push_log_fn(f"Created Docker network: {config.DOCKER_NETWORK}")

    run_kwargs = {
        "image": image_name,
        "detach": True,
        "ports": {f"{container_port}/tcp": port},
        "environment": env_vars,
        "mem_limit": config.CONTAINER_MEM_LIMIT_FRONTEND if project.get("project_type") == "frontend" else config.CONTAINER_MEM_LIMIT_BACKEND,
        "cpu_period": config.CONTAINER_CPU_PERIOD,
        "cpu_quota": config.CONTAINER_CPU_QUOTA,
        "name": safe_name,
        "network": config.DOCKER_NETWORK,
        "restart_policy": {"Name": "unless-stopped"},
    }

    start_cmd = project.get("start_command")
    if start_cmd and start_cmd.strip() and project.get("project_type") != "frontend":
        run_kwargs["command"] = ["sh", "-c", start_cmd.strip()]

    return docker_client.containers.run(**run_kwargs)


def _image_exists(image_tag: str) -> bool:
    try:
        docker_client.images.get(image_tag)
        return True
    except docker.errors.ImageNotFound:
        return False


def run_pipeline(project_id: str):
    """Runs the full deployment pipeline for a single project with auto-rollback protection."""
    import tempfile
    
    # 1. Fetch project info
    res = supabase.table("projects").select("*, users(github_id)").eq("id", project_id).execute()
    if not res.data:
        return
    project = res.data[0]
    github_url = project["github_url"]
    
    # Generate a clean project name for docker
    safe_name = f"deploy-{project_id[:8]}"
    latest_image = f"{safe_name}:latest"
    previous_image = f"{safe_name}:previous"
    candidate_image = f"{safe_name}:candidate"

    # Track whether a working version existed before this deploy starts
    had_existing_image = _image_exists(latest_image)
    old_running_container = False
    try:
        existing_c = docker_client.containers.get(safe_name)
        old_running_container = existing_c.status == "running"
    except Exception:
        pass
    switched_to_new_container = False
    new_image_id = None
    prev_image_id = None
    
    # Use cross-platform temp directory
    deploy_dir = os.path.join(tempfile.gettempdir(), "deployly")
    os.makedirs(deploy_dir, exist_ok=True)
    repo_path = os.path.join(deploy_dir, safe_name)
    
    # Clear old build logs before starting a fresh build
    supabase.table("deploy_logs").delete().eq("project_id", project_id).execute()
    
    update_status(project_id, "BUILDING")
    push_log(project_id, f"Starting build for {github_url}")

    try:
        # 2. Clone the repository (shallow clone for speed)
        if os.path.exists(repo_path):
            shutil.rmtree(repo_path, onerror=force_remove_readonly)
            
        push_log(project_id, "Cloning repository...")
        try:
            branch = sanitize_branch_name(project.get("branch"), default="main")
        except ValueError:
            branch = "main"
        git_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        result = subprocess.run(["git", "clone", "--depth", "1", "-b", branch, "--", github_url, repo_path], capture_output=True, text=True, timeout=300, env=git_env)
        if result.returncode != 0:
            # Retry without -b flag in case the branch doesn't exist (use default branch)
            result = subprocess.run(["git", "clone", "--depth", "1", "--", github_url, repo_path], capture_output=True, text=True, timeout=300, env=git_env)
        if result.returncode != 0:
            raise Exception(f"Git clone failed: {result.stderr}")
        
        if not os.path.exists(repo_path):
            raise Exception("Failed to clone repository. Is it private or invalid?")

        # 2.2 Secret & .env scan across entire cloned repo (masked findings only)
        project_type = project.get("project_type")
        try:
            scan_res = scan_repo(repo_path, project_type=project_type)
            warnings_to_save = scan_res["findings"][:25]
            _safe_project_update(project_id, {"security_warnings": warnings_to_save})
            if scan_res["has_issues"]:
                push_log(
                    project_id,
                    f"[SECURITY] ⚠️ Found {len(scan_res['findings'])} potential secret/.env issue(s) in repository:",
                )
                for item in scan_res["findings"][:10]:
                    preview_part = f" ({item['preview']})" if item.get("preview") else ""
                    push_log(
                        project_id,
                        f"[SECURITY]   - [{item['severity'].upper()}] {item['file']}:{item['line']} — {item['message']}{preview_part}",
                    )
                push_log(
                    project_id,
                    "[SECURITY] Tip: Remove .env/keys from GitHub, rotate exposed keys, and use Dashboard -> Environment Variables.",
                )
            else:
                push_log(project_id, "[SECURITY] ✅ Repo secret scan passed (no .env or exposed keys found).")
        except Exception as scan_err:
            push_log(project_id, f"[SECURITY] Warning: Repo secret scan skipped ({scan_err})")

        # 2.5 Resolve root directory
        root_dir = project.get("root_directory") or "/"
        build_path = os.path.abspath(os.path.join(repo_path, root_dir.lstrip("/\\")))
        if not build_path.startswith(os.path.abspath(repo_path)):
            raise Exception("Invalid root directory (escapes repo)")

        # 3. Detect language
        push_log(project_id, f"Detecting language in {root_dir}...")
        lang = detect_language(build_path, project_type=project_type, root_dir=root_dir)
        push_log(project_id, f"Detected: {lang}")

        # 3.2 Discover backend HTTP routes for the Built-in API Tester
        if project_type != "frontend" and lang != "static":
            try:
                discovered_routes = scan_routes(build_path)
                _safe_project_update(project_id, {"api_routes": discovered_routes})
                if discovered_routes:
                    push_log(project_id, f"[API] Discovered {len(discovered_routes)} route(s) for API Tester.")
            except Exception:
                pass
        else:
            _safe_project_update(project_id, {"api_routes": []})
        
        # 3.5 Check for heavy/unsupported packages that would crash the server
        _check_heavy_packages(project_id, build_path)
        
        env_vars = decrypt_env_vars(project_id)
        build_args = {}
        
        if lang != "dockerfile":
            generate_dockerfile(project_id, build_path, lang, env_vars, build_args, push_log, project_type=project_type)
        else:
            # Project has its own Dockerfile — still pass VITE_/REACT_APP_/NEXT_PUBLIC_ as build args
            # These are needed for frameworks that bake env vars at build time (Vite, CRA, Next.js)
            for k, v in env_vars.items():
                if k.startswith(('VITE_', 'REACT_APP_', 'NEXT_PUBLIC_')):
                    build_args[k] = v
            if build_args:
                push_log(project_id, f"Injected build-time env vars: {list(build_args.keys())}")

        # Auto-generate or harden .dockerignore so .env* files aren't baked into Docker layers
        dockerignore_path = os.path.join(build_path, ".dockerignore")
        if not os.path.exists(dockerignore_path):
            with open(dockerignore_path, "w") as f:
                f.write("node_modules\n.git\n.env\n.env.*\n*.log\ndist\nbuild\n.next\n__pycache__\n*.pyc\n.venv\nvenv\n")
        else:
            try:
                with open(dockerignore_path, "r", encoding="utf-8", errors="ignore") as f:
                    existing_ignore = f.read()
                lines_set = {ln.strip() for ln in existing_ignore.splitlines()}
                if ".env" not in lines_set or ".env.*" not in lines_set:
                    with open(dockerignore_path, "a", encoding="utf-8") as f:
                        f.write("\n# Added by Deployat security guard\n.env\n.env.*\n")
            except Exception:
                pass

        # Write entrypoint.sh for frontend apps (enables runtime API proxying via VITE_API_URL)
        entrypoint_path = os.path.join(build_path, ".deployly-entrypoint.sh")
        if lang == "node" and detect_framework(build_path) and not os.path.exists(entrypoint_path):
            with open(entrypoint_path, "w", newline="\n") as f:
                f.write(FRONTEND_ENTRYPOINT)
            push_log(project_id, "Created entrypoint.sh for frontend API proxying")

        # Log build args for debugging VITE_ injection
        if build_args:
            push_log(project_id, f"Build args detected: {list(build_args.keys())}")

        # 4. Build Docker Image (build to :candidate first so live :latest stays untouched on build error)
        push_log(project_id, "Building Docker image. This may take a minute...")
        
        cmd = ["docker", "build", "-t", candidate_image, build_path]
        # Use cached layers from previous builds for faster redeploys
        if had_existing_image:
            cmd.extend(["--cache-from", latest_image])
            push_log(project_id, "Using cached layers from previous build for speed ⚡")
        # Bust Docker cache when frontend env vars change (VITE_/REACT_APP_/NEXT_PUBLIC_)
        # These are baked into JS at build time — cached builds would use stale values
        if build_args:
            cmd.append("--no-cache")
        for k, v in build_args.items():
            cmd.extend(["--build-arg", f"{k}={v}"])
            
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            bufsize=1
        )
        
        # Background timer: kill the build if it exceeds 20 minutes
        build_timeout = 1200
        build_killed = [False]
        build_done = threading.Event()
        def _kill_on_timeout():
            if not build_done.wait(timeout=build_timeout):
                if process.poll() is None:
                    build_killed[0] = True
                    process.kill()
        
        timer = threading.Thread(target=_kill_on_timeout, daemon=True)
        timer.start()
        
        last_log_time = 0
        try:
            for line in process.stdout:
                clean_line = line.strip()
                if clean_line:
                    # Throttle: ensure at least 50ms between log lines to prevent socket exhaustion on Windows
                    now = time.time()
                    if now - last_log_time < 0.05:
                        time.sleep(0.05)
                    push_log(project_id, f"[BUILD] {clean_line}")
                    last_log_time = time.time()
        finally:
            if process.stdout:
                process.stdout.close()
                
        return_code = process.wait()
        build_done.set()  # Cancel the timeout timer thread immediately
        if build_killed[0]:
            raise Exception("Docker build timed out after 20 minutes. Check your internet connection or reduce dependencies.")
        if return_code != 0:
            raise Exception(f"Docker build failed with exit code {return_code}")
        
        # Brief cooldown to let Windows sockets recover after rapid build log streaming
        time.sleep(2)

        # 5. Promote :latest -> :previous (backup) and :candidate -> :latest
        cand_img = docker_client.images.get(candidate_image)
        new_image_id = cand_img.id
        if had_existing_image:
            try:
                old_img = docker_client.images.get(latest_image)
                prev_image_id = old_img.id
                old_img.tag(safe_name, "previous")
                push_log(project_id, "Saved previous working image as backup for rollback.")
            except Exception:
                pass
        cand_img.tag(safe_name, "latest")
        try:
            docker_client.images.remove(candidate_image)
        except Exception:
            pass

        # 6. Prepare Runtime Port
        port = project.get("port")
        if port:
            port_check = supabase.table("port_registry").select("project_id").eq("port", port).execute()
            if not port_check.data or port_check.data[0].get("project_id") != project_id:
                port = get_free_port(project_id)
        else:
            port = get_free_port(project_id)

        # 7. Stop old container & start new container from :latest
        push_log(project_id, f"Starting container on port {port}...")
        dockerfile_path = os.path.join(build_path, "Dockerfile")
        switched_to_new_container = True
        container = start_container_from_image(
            project=project,
            image_name=latest_image,
            port=port,
            env_vars=env_vars,
            dockerfile_path=dockerfile_path,
            push_log_fn=lambda msg: push_log(project_id, msg),
        )

        # 8. Health Check — wait for container to be running AND responsive
        push_log(project_id, "Running health check...")
        healthy = False
        for attempt in range(15):
            time.sleep(1)
            container.reload()
            restart_count = container.attrs.get("RestartCount", 0)
            if container.status != "running" or restart_count > 0:
                logs = container.logs(tail=30).decode('utf-8', errors='replace')
                push_log(project_id, f"CRASH LOGS:\n{logs}")
                raise Exception(f"Container crashed immediately after starting.\n{logs[-500:]}")
            try:
                resp = requests.get(f"http://127.0.0.1:{port}/", timeout=2)
                if resp.status_code < 500:
                    healthy = True
                    push_log(project_id, f"Health check passed (HTTP {resp.status_code})")
                    break
            except Exception:
                pass
        if not healthy:
            push_log(project_id, "Warning: App is running but not responding to HTTP yet. It may need more startup time.")

        # 9. Success!
        update_status(project_id, "RUNNING", {
            "container_id": container.id,
            "port": port
        })
        _safe_project_update(project_id, {
            "has_previous_version": _image_exists(previous_image),
            "last_deploy_status": "SUCCESS",
            "last_deploy_error": None,
            "detected_runtime": lang,
        })
        redis_client.set(f"last_active:{project_id}", time.time())

        push_log(project_id, "🚀 Deploy successful! App is now live.")
        
        # 10. Update Nginx Load Balancer
        import nginx_config
        nginx_config.generate_nginx_config()


    except Exception as e:
        err_text = str(e)
        push_log(project_id, f"Deploy failed: {err_text}")

        # Clean up any leftover :candidate tag
        try:
            if _image_exists(candidate_image):
                docker_client.images.remove(candidate_image, force=True)
        except Exception:
            pass

        # --- AUTO-ROLLBACK PROTECTION ---
        rolled_back = False

        # Case A: Build failed BEFORE we stopped the old running container
        if not switched_to_new_container and old_running_container and had_existing_image:
            try:
                live_c = docker_client.containers.get(safe_name)
                if live_c.status == "running":
                    update_status(project_id, "RUNNING")
                    _safe_project_update(project_id, {
                        "has_previous_version": _image_exists(previous_image),
                        "last_deploy_status": "FAILED_KEPT_PREVIOUS",
                        "last_deploy_error": err_text[:1000],
                    })
                    push_log(project_id, "🛡️ Build failed before cutover — kept previous working version running with zero downtime.")
                    rolled_back = True
            except Exception:
                pass

        # Case B: New container crashed AFTER cutover — restore :previous image
        if not rolled_back and switched_to_new_container and _image_exists(previous_image):
            push_log(project_id, "🔄 New version failed health check — attempting automatic rollback to previous version...")
            try:
                try:
                    broken_c = docker_client.containers.get(safe_name)
                    broken_c.stop(timeout=1)
                    broken_c.remove(force=True)
                except Exception:
                    pass

                prev_img = docker_client.images.get(previous_image)
                prev_img.tag(safe_name, "latest")
                try:
                    docker_client.images.remove(previous_image)
                except Exception:
                    pass
                if new_image_id and prev_image_id and new_image_id != prev_image_id:
                    try:
                        docker_client.images.remove(new_image_id, force=True)
                    except Exception:
                        pass

                rb_port = project.get("port") or get_free_port(project_id)
                rb_container = start_container_from_image(
                    project=project,
                    image_name=latest_image,
                    port=rb_port,
                    push_log_fn=lambda msg: push_log(project_id, msg),
                )
                time.sleep(3)
                rb_container.reload()
                if rb_container.status == "running":
                    update_status(project_id, "RUNNING", {
                        "container_id": rb_container.id,
                        "port": rb_port,
                    })
                    _safe_project_update(project_id, {
                        "has_previous_version": False,
                        "last_deploy_status": "ROLLED_BACK",
                        "last_deploy_error": err_text[:1000],
                    })
                    redis_client.set(f"last_active:{project_id}", time.time())
                    push_log(project_id, "✅ Auto-rollback succeeded! Previous working version is back live.")
                    import nginx_config
                    nginx_config.generate_nginx_config()
                    rolled_back = True
                else:
                    push_log(project_id, "Auto-rollback container also failed to stay running.")
            except Exception as rb_err:
                push_log(project_id, f"Auto-rollback error: {rb_err}")

        if not rolled_back:
            update_status(project_id, "FAILED")
            _safe_project_update(project_id, {
                "has_previous_version": _image_exists(previous_image),
                "last_deploy_status": "FAILED",
                "last_deploy_error": err_text[:1000],
            })

            # Release the port so it can be reused by future deploys
            try:
                supabase.table("port_registry").update({
                    "in_use": False, "project_id": None
                }).eq("project_id", project_id).execute()
                push_log(project_id, "🔓 Released port allocation.")
            except Exception:
                pass
            
            # Auto-cleanup failed containers and images
            try:
                container = docker_client.containers.get(safe_name)
                container.remove(force=True)
                push_log(project_id, "🧹 Cleaned up failed container.")
            except Exception:
                pass
            
            try:
                docker_client.images.remove(latest_image, force=True)
                push_log(project_id, "🧹 Cleaned up failed image.")
            except Exception:
                pass
        
    finally:
        # Always clean up the cloned code
        if os.path.exists(repo_path):
            shutil.rmtree(repo_path, onerror=force_remove_readonly)
            push_log(project_id, "Cleaned up temporary build files.")




# WORKER — Pulls jobs from Redis queue and processes them sequentially
# =============================================================================

def start_worker():
    """Infinite loop that pulls jobs from Redis and builds them sequentially."""
    print("Builder Worker Started! Waiting for jobs in the queue...")
    while not shutdown_event.is_set():
        try:
            project_id = redis_client.lpop("build_queue")
            if not project_id:
                shutdown_event.wait(timeout=2)
                continue
            print(f"Picked up job for project: {project_id}")
            run_pipeline(project_id)
        except Exception as e:
            print(f"Worker Error: {str(e)}")
            shutdown_event.wait(timeout=5)
    print("Builder Worker shutting down gracefully.")

if __name__ == "__main__":
    start_worker()
