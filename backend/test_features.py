"""
Offline unit tests for Deployat dev2 features:
1. Secret scanner & redaction (secret_scanner.py & ai_context.py)
2. Backend HTTP route scanner (route_scanner.py)
3. AI context formatting & log selection (ai_context.py)
4. Rollback & container port detection helpers (builder.py)
"""
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from secret_scanner import mask_value, redact, scan_repo
from route_scanner import scan_routes
from ai_context import format_project_summary, select_log_lines


class TestSecretScanner(unittest.TestCase):
    def test_redact_masks_tokens_and_db_passwords_but_keeps_localhost_urls(self):
        sample = (
            "OPENAI_KEY=sk-proj-1234567890abcdef123456\n"
            "DATABASE_URL=postgres://admin:SuperSecretPass123@db.example.com:5432/app\n"
            "LOCAL_URL=postgres://localhost:5432/app\n"
            "API_URL=https://api.example.com\n"
            "const x = process.env.API_KEY;\n"
        )
        redacted, count = redact(sample)
        self.assertGreaterEqual(count, 2)
        self.assertNotIn("SuperSecretPass123", redacted)
        self.assertNotIn("1234567890abcdef", redacted)
        self.assertIn("postgres://admin:[REDACTED]@db.example.com:5432/app", redacted)
        self.assertIn("process.env.API_KEY", redacted)

    def test_scan_repo_catches_env_keys_and_skips_examples_and_node_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Committed .env with real secret
            with open(os.path.join(tmp, ".env"), "w") as f:
                f.write("JWT_SECRET=super_secret_jwt_value_99999\nPORT=8080\n")

            # Safe .env.example with placeholders (should be ignored)
            with open(os.path.join(tmp, ".env.example"), "w") as f:
                f.write(
                    "DATABASE_PASSWORD=your_database_password\n"
                    "JWT_SECRET=change_this_to_a_secure_random_string\n"
                    "DATABASE_SSL=true\n"
                )

            # .env.example with an accidentally leaked real secret (should be caught!)
            sub = os.path.join(tmp, "server")
            os.makedirs(sub)
            with open(os.path.join(sub, ".env.example"), "w") as f:
                f.write("JWT_SECRET=real_leaked_secret_value_998877\n")

            # Ignored node_modules secret
            nm = os.path.join(tmp, "node_modules", "pkg")
            os.makedirs(nm)
            with open(os.path.join(nm, ".env"), "w") as f:
                f.write("AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE\n")

            # Hardcoded Google API key in src
            src = os.path.join(tmp, "src")
            os.makedirs(src)
            with open(os.path.join(src, "config.js"), "w") as f:
                f.write('export const KEY = "AIzaSyD-1234567890abcdefghijklmnopqrstuv";\n')

            result = scan_repo(tmp, project_type="backend")
            self.assertTrue(result["has_issues"])
            self.assertIn(".env", result["env_files"])
            files = {item["file"] for item in result["findings"]}
            self.assertIn(".env", files)
            self.assertIn("server/.env.example", files)
            self.assertIn("src/config.js", files)
            self.assertNotIn(".env.example", files)
            self.assertNotIn("node_modules/pkg/.env", files)

            # Ensure raw secret value is never returned in findings
            serialized = str(result)
            self.assertNotIn("super_secret_jwt_value_99999", serialized)
            self.assertNotIn("real_leaked_secret_value_998877", serialized)
            self.assertNotIn("AIzaSyD-1234567890abcdefghijklmnopqrstuv", serialized)

    def test_mask_value(self):
        self.assertEqual(mask_value("short"), "****")
        self.assertEqual(mask_value("AIzaSyD1234567890xyz"), "AIza****xyz")


class TestRouteScanner(unittest.TestCase):
    def test_scans_express_mounts_ignores_comments_and_handles_python_go(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "index.js"), "w") as f:
                f.write(
                    "const searchRoutes = require('./search');\n"
                    "app.get('/api/health', (req, res) => {});\n"
                    "app.use('/api/sellers', require('./auth'));\n"
                    "app.use('/api/search', searchRoutes);\n"
                )
            with open(os.path.join(tmp, "auth.js"), "w") as f:
                f.write("router.post('/login', loginHandler);\n")
            with open(os.path.join(tmp, "search.js"), "w") as f:
                f.write(
                    "router.get('/', searchAll);\n"
                    "router.get('/shops', searchShops);\n"
                )
            with open(os.path.join(tmp, "errorHandler.js"), "w") as f:
                f.write(
                    "/**\n"
                    " * Usage:\n"
                    " * router.get('/path', asyncHandler(...));\n"
                    " */\n"
                    "// router.post('/commented-out', fn);\n"
                )
            with open(os.path.join(tmp, "routes.py"), "w") as f:
                f.write(
                    "from fastapi import APIRouter\n"
                    'router = APIRouter(prefix="/v1")\n'
                    '@router.get("/items")\n'
                    "def list_items(): pass\n"
                )
            with open(os.path.join(tmp, "flask_app.py"), "w") as f:
                f.write(
                    '@app.route("/status", methods=["GET", "POST"])\n'
                    "def status(): pass\n"
                )
            with open(os.path.join(tmp, "main.go"), "w") as f:
                f.write(
                    'r.GET("/ping", pingHandler)\n'
                    'http.HandleFunc("/metrics", metricsHandler)\n'
                )

            routes = scan_routes(tmp)
            pairs = {(r["method"], r["path"]) for r in routes}
            self.assertIn(("GET", "/api/health"), pairs)
            self.assertIn(("POST", "/api/sellers/login"), pairs)
            self.assertIn(("GET", "/api/search"), pairs)
            self.assertIn(("GET", "/api/search/shops"), pairs)
            self.assertNotIn(("GET", "/path"), pairs)
            self.assertNotIn(("POST", "/commented-out"), pairs)
            self.assertNotIn(("POST", "/login"), pairs)
            self.assertIn(("GET", "/v1/items"), pairs)
            self.assertIn(("GET", "/status"), pairs)
            self.assertIn(("POST", "/status"), pairs)
            self.assertIn(("GET", "/ping"), pairs)
            self.assertIn(("GET", "/metrics"), pairs)


class TestAiContext(unittest.TestCase):
    def test_format_project_summary_includes_scan_rollback_and_siblings(self):
        proj = {
            "id": "p1",
            "name": "my-frontend",
            "project_type": "frontend",
            "status": "RUNNING",
            "detected_runtime": "node",
            "last_deploy_status": "ROLLED_BACK",
            "last_deploy_error": "Container crashed on startup",
            "has_previous_version": False,
            "github_url": "https://github.com/u/repo",
            "security_warnings": [{"severity": "critical", "file": ".env", "line": 1, "message": "Exposed env"}],
            "api_routes": [{"method": "GET", "path": "/health"}],
        }
        sibling = {"id": "p2", "name": "my-backend", "project_type": "backend", "status": "RUNNING", "subdomain": "api"}
        summary = format_project_summary(
            proj,
            [sibling],
            ["VITE_API_URL"],
            "https://my-frontend.deployat.me",
            sibling_env_keys={"p2": ["DATABASE_URL", "JWT_SECRET"]},
        )
        self.assertIn("ROLLED_BACK", summary)
        self.assertIn("Repo Secret Scan Warnings (1)", summary)
        self.assertIn("DATABASE_URL, JWT_SECRET", summary)
        self.assertIn("GET /health", summary)

    def test_select_log_lines_keeps_errors_and_milestones(self):
        lines = [f"[BUILD] step {i}" for i in range(100)]
        lines.insert(20, "[BUILD] Error: Cannot find module express")
        lines.append("==> Status updated to FAILED")
        selected = select_log_lines(lines)
        joined = "\n".join(selected)
        self.assertIn("Error: Cannot find module express", joined)
        self.assertIn("Status updated to FAILED", joined)


class TestBuilderHelpers(unittest.TestCase):
    def test_detect_container_port_prefers_user_port_then_dockerfile_then_image(self):
        # Mock external services before importing builder
        mock_docker_mod = MagicMock()
        mock_redis_mod = MagicMock()
        mock_supabase_mod = MagicMock()
        with patch.dict(
            sys.modules,
            {"docker": mock_docker_mod, "redis": mock_redis_mod, "database": mock_supabase_mod},
        ):
            import builder

            with tempfile.TemporaryDirectory() as tmp:
                df = os.path.join(tmp, "Dockerfile")
                with open(df, "w") as f:
                    f.write("FROM node:20\nEXPOSE 4000\n")

                # 1. Auto-detect EXPOSE when user didn't set PORT
                env1 = {}
                p1 = builder._detect_container_port(env1, "img:latest", dockerfile_path=df)
                self.assertEqual(p1, "4000")
                self.assertEqual(env1["PORT"], "4000")

                # 2. User PORT takes priority over EXPOSE
                env2 = {"PORT": "5050"}
                p2 = builder._detect_container_port(env2, "img:latest", dockerfile_path=df)
                self.assertEqual(p2, "5050")

                # 3. Fallback to image ExposedPorts when no Dockerfile on disk
                mock_img = MagicMock()
                mock_img.attrs = {"Config": {"ExposedPorts": {"3000/tcp": {}}}}
                builder.docker_client.images.get.return_value = mock_img
                env3 = {}
                p3 = builder._detect_container_port(env3, "img:latest", dockerfile_path=None)
                self.assertEqual(p3, "3000")


class TestGitUtilsAndSystemMetrics(unittest.TestCase):
    def test_sanitize_branch_name_and_matching(self):
        from git_utils import sanitize_branch_name, branch_matches_project

        self.assertEqual(sanitize_branch_name(None), "main")
        self.assertEqual(sanitize_branch_name("  dev2 "), "dev2")
        self.assertEqual(sanitize_branch_name("release/v1.0"), "release/v1.0")
        for bad in ("-upload-pack=evil", "../main", "feat//branch", "bad branch", "foo.lock"):
            with self.assertRaises(ValueError):
                sanitize_branch_name(bad)

        self.assertTrue(branch_matches_project("main", None))
        self.assertTrue(branch_matches_project("dev2", "dev2"))
        self.assertFalse(branch_matches_project("main", "dev2"))

    def test_compute_cpu_percent(self):
        mock_docker_mod = MagicMock()
        mock_config_mod = MagicMock()
        mock_config_mod.CONTAINER_MEM_LIMIT_BACKEND = "512m"
        mock_config_mod.CONTAINER_MEM_LIMIT_FRONTEND = "128m"
        mock_config_mod.MAX_APPS_PER_USER = 5
        with patch.dict(sys.modules, {"docker": mock_docker_mod, "config": mock_config_mod}):
            import routes.system as sys_routes

            sample_stats = {
                "cpu_stats": {"cpu_usage": {"total_usage": 200_000_000}, "system_cpu_usage": 1_000_000_000, "online_cpus": 2},
                "precpu_stats": {"cpu_usage": {"total_usage": 100_000_000}, "system_cpu_usage": 500_000_000},
            }
            # (100M / 500M) * 2 * 100 = 40.0%
            self.assertEqual(sys_routes._compute_cpu_percent(sample_stats), 40.0)
            self.assertEqual(sys_routes._compute_cpu_percent({}), 0.0)


if __name__ == "__main__":
    unittest.main()
