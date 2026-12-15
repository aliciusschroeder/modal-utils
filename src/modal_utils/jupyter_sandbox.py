"""
Modal JupyterSandbox - Launch Jupyter notebooks in Modal sandboxes.

This module provides a convenient way to create and manage Jupyter notebook
sessions running in Modal sandboxes with automatic cleanup and status monitoring.
"""

import atexit
import json
import secrets
import signal
import sys
import threading
import time
import urllib.request
import webbrowser
import weakref
from dataclasses import dataclass, field
from typing import Optional, Sequence

import modal

from modal_utils.helpers.volumes import (
    cast_volumes,
    T_SANDBOX_VOLUMES,
    ModalVolumeDict
)


# =============================================================================
# Constants
# =============================================================================

JUPYTER_PORT = 8888
NOTEBOOK_TIMEOUT = 60 * 60 * 2  # 2 hours
STARTUP_TIMEOUT = 5 * 60  # 5 minutes
STATUS_CHECK_INTERVAL = 30


# =============================================================================
# Global Sandbox Registry & Cleanup
# =============================================================================

_active_sandboxes: weakref.WeakSet = weakref.WeakSet()
_cleanup_initialized = False


def _register_global_cleanup():
    """Register cleanup handlers for signals and program exit (once only)."""
    global _cleanup_initialized
    if _cleanup_initialized:
        return

    def cleanup_handler(signum=None, frame=None):
        if signum:
            print(f"\n🏖️  Received signal {signum}, cleaning up...")
        else:
            print("🏖️  Python is exiting, cleaning up sandboxes...")

        for sandbox in list(_active_sandboxes):
            try:
                sandbox.stop()
            except Exception as e:
                print(f"🏖️  Error during cleanup: {e}")

        if signum:
            sys.exit(0)

    signal.signal(signal.SIGINT, cleanup_handler)
    signal.signal(signal.SIGTERM, cleanup_handler)
    atexit.register(cleanup_handler)

    _cleanup_initialized = True


# =============================================================================
# Configuration
# =============================================================================

@dataclass
class JupyterConfig:
    """Configuration for a Jupyter sandbox session."""

    image: modal.Image = field(default_factory=modal.Image.debian_slim)
    app: Optional[modal.App] = None
    app_name: Optional[str] = None
    volumes: ModalVolumeDict = field(default_factory=dict)
    secrets: Sequence[modal.Secret] = field(default_factory=list)
    gpu: Optional[str] = None
    install_jupyter: bool = True
    timeout: int = NOTEBOOK_TIMEOUT
    open_browser: bool = True

    def __post_init__(self):
        if self.app is None and self.app_name is None:
            raise ValueError("Either 'app' or 'app_name' must be provided.")

    def get_or_create_app(self) -> modal.App:
        """Resolve or create the Modal app."""
        if self.app is not None:
            if not self.app.name:
                raise ValueError("App must have a valid name.")
            return modal.App.lookup(self.app.name)

        return modal.App.lookup(self.app_name or "unnamed_app", create_if_missing=True)

    def get_image(self) -> modal.Image:
        """Get the image, with Jupyter installed if configured."""
        if self.install_jupyter:
            return self.image.uv_pip_install("jupyterlab")
        return self.image

    def get_sandbox_volumes(self) -> T_SANDBOX_VOLUMES:
        """Convert volumes to sandbox-compatible format."""
        return cast_volumes(self.volumes, target="sandbox")


# =============================================================================
# Status Monitor
# =============================================================================

class StatusMonitor:
    """Background thread that monitors sandbox and Jupyter health."""

    def __init__(self, sandbox: "JupyterSandbox"):
        self._sandbox_ref = weakref.ref(sandbox)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self):
        """Start the monitoring thread."""
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._thread.start()

    def stop(self, timeout: float = STATUS_CHECK_INTERVAL + 5):
        """Stop the monitoring thread and wait for it to finish."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                print("🏖️  Warning: Status monitor thread did not stop cleanly.")
        self._thread = None

    def _monitor_loop(self):
        """Main monitoring loop."""
        while not self._stop_event.is_set():
            sandbox = self._sandbox_ref()
            if sandbox is None:
                return

            try:
                self._check_sandbox_health(sandbox)
            except Exception as e:
                print(f"🏖️  Error in status monitor: {e}")

            self._stop_event.wait(timeout=STATUS_CHECK_INTERVAL)

    def _check_sandbox_health(self, sandbox: "JupyterSandbox"):
        """Check if sandbox and Jupyter are still running."""
        if sandbox._modal_sandbox is None:
            return

        exit_code = sandbox._modal_sandbox.poll()
        if exit_code is not None:
            print(f"🏖️  Sandbox has terminated with exit code {exit_code}.")
            self._stop_event.set()
            return

        if not sandbox._is_jupyter_responding():
            print("🏖️  Warning: Jupyter server is not responding.")


# =============================================================================
# Main Class
# =============================================================================

class JupyterSandbox:
    """
    A managed Jupyter notebook session running in a Modal sandbox.

    Usage:
        # As context manager (recommended)
        with JupyterSandbox(app_name="my-app") as sandbox:
            print(f"Jupyter URL: {sandbox.url}")
            # ... do work ...

        # Manual management
        sandbox = JupyterSandbox(app_name="my-app")
        sandbox.start()
        # ... do work ...
        sandbox.stop()

    Args:
        image: Modal image to use for the sandbox
        app: Existing Modal App instance
        app_name: Name for the Modal app (creates if doesn't exist)
        volumes: Dictionary of Modal volumes to mount
        secrets: Sequence of Modal secrets to inject
        gpu: GPU type to request (e.g., "T4", "A100")
        install_jupyter: Whether to install JupyterLab in the image
        open_browser: Whether to open browser automatically (not yet implemented)
        sb_timeout: Sandbox timeout in seconds
        wait_for_confirmation: Wait for user confirmation after sandbox creation
    """

    def __init__(
        self,
        image: modal.Image = modal.Image.debian_slim(),
        app: Optional[modal.App] = None,
        app_name: Optional[str] = None,
        volumes: ModalVolumeDict = {},
        secrets: Sequence[modal.Secret] = [],
        install_jupyter: bool = True,
        gpu: Optional[str] = None,
        open_browser: bool = True,
        sb_timeout: int = NOTEBOOK_TIMEOUT,
        wait_for_confirmation: bool = False,
    ):
        self._config = JupyterConfig(
            image=image,
            app=app,
            app_name=app_name,
            volumes=volumes,
            secrets=list(secrets),
            gpu=gpu,
            install_jupyter=install_jupyter,
            timeout=sb_timeout,
            open_browser=open_browser,
        )
        self._wait_for_confirmation = wait_for_confirmation

        # Runtime state
        self._modal_sandbox: Optional[modal.Sandbox] = None
        self._tunnel = None
        self._token: Optional[str] = None
        self._status_monitor: Optional[StatusMonitor] = None

        # Cleanup management
        self._cleanup_lock = threading.Lock()
        self._is_cleaned_up = False

        # Register for global cleanup
        _active_sandboxes.add(self)
        _register_global_cleanup()

    # -------------------------------------------------------------------------
    # Public Properties
    # -------------------------------------------------------------------------

    @property
    def url(self) -> Optional[str]:
        """The full Jupyter URL with authentication token."""
        if self._tunnel is None or self._token is None:
            return None
        return f"{self._tunnel.url}/?token={self._token}"

    @property
    def is_running(self) -> bool:
        """Whether the sandbox is currently running."""
        return self._modal_sandbox is not None and self._modal_sandbox.poll() is None

    @property
    def sandbox_id(self) -> Optional[str]:
        """The Modal sandbox object ID."""
        if self._modal_sandbox is None:
            return None
        return self._modal_sandbox.object_id

    # -------------------------------------------------------------------------
    # Public Methods
    # -------------------------------------------------------------------------

    def start(self):
        """Start the Jupyter sandbox."""
        if self.is_running:
            print("🏖️  Sandbox is already running.")
            return

        try:
            self._create_sandbox()
        except Exception as e:
            print(f"🏖️  Failed to start sandbox: {e}")
            return

        if not self._wait_for_jupyter_ready():
            print("🏖️  Timed out waiting for Jupyter to start.")
            print("🏖️  Cleaning up sandbox...")
            self.stop()
            return

        self._start_status_monitor()
        self._print_ready_message()

    def stop(self):
        """Stop the Jupyter sandbox and clean up resources."""
        with self._cleanup_lock:
            if self._is_cleaned_up:
                return

            if self._modal_sandbox is None:
                print("🏖️  No active sandbox to terminate.")
                self._is_cleaned_up = True
                return

            self._stop_status_monitor()
            self._terminate_sandbox()
            self._reset_state()

            print("🏖️  Sandbox terminated.")

    # -------------------------------------------------------------------------
    # Context Manager
    # -------------------------------------------------------------------------

    def __enter__(self) -> "JupyterSandbox":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        self.stop()
        return False

    # -------------------------------------------------------------------------
    # Private Methods - Sandbox Lifecycle
    # -------------------------------------------------------------------------

    def _create_sandbox(self):
        """Create and start the Modal sandbox with Jupyter."""
        self._token = secrets.token_urlsafe(13)

        app = self._config.get_or_create_app()
        image = self._config.get_image()
        volumes = self._config.get_sandbox_volumes()
        secrets_with_token = self._build_secrets_with_token()

        print("🏖️  Creating sandbox...")

        with modal.enable_output():
            self._modal_sandbox = modal.Sandbox.create(
                "jupyter", "lab",
                "--no-browser",
                "--allow-root",
                "--ip=0.0.0.0",
                f"--port={JUPYTER_PORT}",
                "--LabApp.allow_origin='*'",
                "--LabApp.allow_remote_access=1",
                encrypted_ports=[JUPYTER_PORT],
                app=app,
                image=image,
                volumes=volumes,
                secrets=secrets_with_token,
                timeout=self._config.timeout,
                gpu=self._config.gpu,
            )

        print(f"🏖️  Sandbox ID: {self._modal_sandbox.object_id}")

        if self._wait_for_confirmation:
            input(
                "Press Enter to continue once you have confirmed the sandbox is ready...")

        self._tunnel = self._modal_sandbox.tunnels()[JUPYTER_PORT]
        print(f"🏖️  Jupyter notebook is running at: {self.url}")

    def _build_secrets_with_token(self) -> list[modal.Secret]:
        """Build the secrets list including the Jupyter token."""
        token_secret = modal.Secret.from_dict({"JUPYTER_TOKEN": self._token})
        shell_setting = modal.Secret.from_dict({"SHELL": "/bin/bash"})
        return list(self._config.secrets) + [token_secret, shell_setting]

    def _terminate_sandbox(self):
        """Terminate the Modal sandbox with timeout."""
        print("🏖️  Terminating sandbox...")
        if self._modal_sandbox is None:
            print("🏖️  No sandbox to terminate.")
            return

        try:
            self._modal_sandbox.terminate()
            self._wait_for_termination()
        except Exception as e:
            print(f"🏖️  Error during sandbox termination: {e}")

    def _wait_for_termination(self):
        """Wait for sandbox to fully terminate."""
        if self._modal_sandbox is None:
            return

        start_time = time.time()
        while time.time() - start_time < STARTUP_TIMEOUT:
            if self._modal_sandbox.poll() is not None:
                return
            time.sleep(1)
        print("🏖️  Warning: Sandbox termination timed out.")

    def _reset_state(self):
        """Reset all runtime state after cleanup."""
        self._modal_sandbox = None
        self._tunnel = None
        self._token = None
        self._is_cleaned_up = True

    # -------------------------------------------------------------------------
    # Private Methods - Jupyter Health
    # -------------------------------------------------------------------------

    def _is_jupyter_responding(self) -> bool:
        """Check if Jupyter server is responding to API requests."""
        if self._tunnel is None or self._token is None:
            return False

        try:
            url = f"{self._tunnel.url}/api/status?token={self._token}"
            response = urllib.request.urlopen(url, timeout=10)
            if response.getcode() == 200:
                data = json.loads(response.read().decode())
                return data.get("started", False)
        except Exception:
            pass

        return False

    def _wait_for_jupyter_ready(self) -> bool:
        """Wait for Jupyter to become ready, returns True if successful."""
        start_time = time.time()
        while time.time() - start_time < STARTUP_TIMEOUT:
            if self._is_jupyter_responding():
                return True
            time.sleep(1)
        return False

    # -------------------------------------------------------------------------
    # Private Methods - Status Monitor
    # -------------------------------------------------------------------------

    def _start_status_monitor(self):
        """Start the background status monitor."""
        self._status_monitor = StatusMonitor(self)
        self._status_monitor.start()

    def _stop_status_monitor(self):
        """Stop the background status monitor."""
        if self._status_monitor:
            self._status_monitor.stop()
            self._status_monitor = None

    # -------------------------------------------------------------------------
    # Private Methods - UI
    # -------------------------------------------------------------------------

    def _print_ready_message(self):
        """Print user-friendly ready message."""
        print("🏖️  Jupyter is up and running!")

        if sys.flags.interactive:
            print("🏖️  Run .stop() to terminate the sandbox when done.")
        else:
            print("🏖️  To end the session, run `sandbox.stop()`")
            print("🏖️  Make sure sandbox is stopped when done to avoid extra charges.")

    # -------------------------------------------------------------------------
    # Destructor
    # -------------------------------------------------------------------------

    def __del__(self):
        """Best-effort cleanup on garbage collection."""
        if not getattr(self, '_is_cleaned_up', True) and getattr(self, '_modal_sandbox', None):
            try:
                if self._modal_sandbox is None:
                    return
                self._modal_sandbox.terminate()
            except Exception:
                pass


# =============================================================================
# Convenience Functions
# =============================================================================

def launch_image(
    registry_name: str,
    app_name: Optional[str] = None,
    add_python: Optional[str] = None,
    volumes: ModalVolumeDict = {},
    secrets: Sequence[modal.Secret] = [],
    gpu: Optional[str] = None,
) -> JupyterSandbox:
    """
    Launch a Jupyter sandbox from a Docker registry image.

    Args:
        registry_name: Docker registry image name (e.g., "python:3.11-slim")
        app_name: Optional name for the Modal app (defaults to image name)
        add_python: Optional Python version to add to the image
        volumes: Dictionary of Modal volumes to mount
        secrets: Sequence of Modal secrets to inject
        gpu: GPU type to request (e.g., "T4", "A100")

    Returns:
        JupyterSandbox instance with the notebook running

    Example:
        sandbox = launch_image("pytorch/pytorch:2.0.0-cuda11.7-cudnn8-runtime", gpu="T4")
    """
    derived_app_name = app_name or registry_name.split("/")[-1].split(":")[0]
    image = modal.Image.from_registry(registry_name, add_python=add_python)

    sandbox = JupyterSandbox(
        image=image,
        app_name=derived_app_name,
        volumes=volumes,
        secrets=secrets,
        gpu=gpu,
    )
    sandbox.start()
    return sandbox

