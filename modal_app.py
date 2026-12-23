"""Modal deployment entrypoint for Junto Demo Mode (JUNTO_DEMO_MODE=1).

Manual workflow:
    python -m modal setup
    modal serve modal_app.py
    modal deploy modal_app.py

This file does not affect local production execution (JUNTO_DEMO_MODE=0).
"""

import os
import shlex
import subprocess
from pathlib import Path

import modal

APP_NAME = "junto-demo"
APP_ROOT = Path(__file__).parent
REMOTE_APP_DIR = "/app"
APP_USER = "appuser"
APP_HOME_DIR = f"/home/{APP_USER}"
HF_HOME_DIR = "/opt/cache/huggingface"
SENTENCE_TRANSFORMERS_HOME_DIR = f"{HF_HOME_DIR}/sentence_transformers"

LOCAL_IGNORE = [
    "**/__pycache__/**",
    "**/__pycache__",
    "**/*.py[cod]",
    "**/*.log",
    "**/*.log.*",
    "**/.DS_Store",
    "**/.git/**",
    "**/.env",
    "**/.env.*",
    "**/*.pem",
    "**/*.key",
    "**/*.pkl",
    "**/*.pickle",
    "**/*.joblib",
    "**/*.db",
    "**/*.sqlite*",
]

STREAMLIT_IGNORE = [
    *LOCAL_IGNORE,
    "secrets.toml",
]

CONFIG_IGNORE = [
    *LOCAL_IGNORE,
    "settings.local.yaml",
]

UI_IGNORE = [
    *LOCAL_IGNORE,
    "themes/*/references/**",
    "themes/*/references",
]


def _build_image() -> modal.Image:
    """Build the native Debian slim image with CPU-only PyTorch and cached e5-base."""
    requirements_demo = APP_ROOT / "requirements-demo.txt"

    image = (
        modal.Image.debian_slim(python_version="3.12")
        .env(
            {
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUNBUFFERED": "1",
                "PIP_NO_CACHE_DIR": "1",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                "HF_HOME": HF_HOME_DIR,
                "SENTENCE_TRANSFORMERS_HOME": SENTENCE_TRANSFORMERS_HOME_DIR,
            }
        )
        .pip_install(
            "torch",
            index_url="https://download.pytorch.org/whl/cpu",
        )
        .pip_install_from_requirements(str(requirements_demo))
        .run_commands(
            f"useradd -m -u 1000 {APP_USER}",
            f"mkdir -p {HF_HOME_DIR} {SENTENCE_TRANSFORMERS_HOME_DIR} {REMOTE_APP_DIR}/logs",
            'python -c "from sentence_transformers import SentenceTransformer; '
            "SentenceTransformer('intfloat/multilingual-e5-base')\"",
            f"chmod -R a+rX {HF_HOME_DIR}",
            f"chown -R {APP_USER}:{APP_USER} {REMOTE_APP_DIR}/logs {APP_HOME_DIR}",
        )
        .env(
            {
                "JUNTO_DEMO_MODE": "1",
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "HF_HOME": HF_HOME_DIR,
                "SENTENCE_TRANSFORMERS_HOME": SENTENCE_TRANSFORMERS_HOME_DIR,
                "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false",
            }
        )
        # Whitelist aligned with Dockerfile.demo (kept last so Modal mounts efficiently).
        .add_local_file(
            str(APP_ROOT / "app_config.py"),
            f"{REMOTE_APP_DIR}/app_config.py",
        )
        .add_local_file(
            str(APP_ROOT / "ollama_client.py"),
            f"{REMOTE_APP_DIR}/ollama_client.py",
        )
        .add_local_file(
            str(APP_ROOT / "demo_data" / "snapshot.json"),
            f"{REMOTE_APP_DIR}/demo_data/snapshot.json",
        )
        .add_local_dir(
            str(APP_ROOT / "config"),
            f"{REMOTE_APP_DIR}/config",
            ignore=CONFIG_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / ".streamlit"),
            f"{REMOTE_APP_DIR}/.streamlit",
            ignore=STREAMLIT_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / "demo"),
            f"{REMOTE_APP_DIR}/demo",
            ignore=LOCAL_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / "db"),
            f"{REMOTE_APP_DIR}/db",
            ignore=LOCAL_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / "ranking"),
            f"{REMOTE_APP_DIR}/ranking",
            ignore=LOCAL_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / "onboarding"),
            f"{REMOTE_APP_DIR}/onboarding",
            ignore=LOCAL_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / "enrichment"),
            f"{REMOTE_APP_DIR}/enrichment",
            ignore=LOCAL_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / "ingestion"),
            f"{REMOTE_APP_DIR}/ingestion",
            ignore=LOCAL_IGNORE,
        )
        .add_local_dir(
            str(APP_ROOT / "ui"),
            f"{REMOTE_APP_DIR}/ui",
            ignore=UI_IGNORE,
        )
    )
    return image


app = modal.App(APP_NAME)
image = _build_image()


@app.function(
    image=image,
    min_containers=0,
    max_containers=1,
    scaledown_window=300,
    cpu=(0.5, 2.0),
    memory=(1024, 4096),
)
@modal.concurrent(max_inputs=30)
@modal.web_server(port=8000, startup_timeout=120)
def serve():
    """Start Streamlit in Demo Mode inside /app as non-root (keeps relative logs/ working)."""
    cmd = (
        "streamlit run ui/app.py "
        "--server.port=8000 "
        "--server.address=0.0.0.0 "
        "--server.headless=true "
        "--server.enableCORS=false "
        "--server.enableXsrfProtection=false "
        "--server.fileWatcherType=none "
        "--server.maxUploadSize=1 "
        "--server.maxMessageSize=50 "
        "--client.showErrorDetails=none "
        "--global.developmentMode=false"
    )
    env = os.environ.copy()
    env["HOME"] = APP_HOME_DIR
    subprocess.Popen(shlex.split(cmd), cwd=REMOTE_APP_DIR, env=env, user=APP_USER)
