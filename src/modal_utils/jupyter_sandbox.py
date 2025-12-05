import atexit
import json
import secrets
import signal
import sys
import threading
import time
import urllib.request
import weakref
from dataclasses import dataclass
from typing import Optional, Sequence
import webbrowser

import modal

from modal_utils.helpers import cast_volumes

from .helpers.cast_volumes import T_CLS_VOLUMES, T_SANDBOX_VOLUMES, ModalVolumeDict

JUPYTER_PORT = 8888

NOTEBOOK_TIMEOUT = 60 * 60 * 2  # 2 hours
STARTUP_TIMEOUT = 5 * 60  # 5 minutes
CHECK_INTERVAL = 30

_active_sandboxes = weakref.WeakSet()


@dataclass
class SandboxParams:
    app: modal.App
    image: modal.Image
    volumes: T_SANDBOX_VOLUMES
    secrets: Sequence[modal.Secret]


@dataclass
class JupyterSandboxParams:
    app: modal.App
    image: modal.Image
    volumes: ModalVolumeDict
    secrets: Sequence[modal.Secret]
    install_jupyter: bool = True
    gpu: Optional[str] = None


class JupyterSandbox:
    _cleanup_registered = False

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
        if app is None and app_name is None:
            raise ValueError("Either app or app_name must be provided.")
        app = modal.App.lookup(app_name or "unnamed_app",
                               create_if_missing=True) if app is None else app
        self.tunnel = None
        self.sb = None
        self.token = None
        self.url = None
        self.params = JupyterSandboxParams(
            app=app,
            image=image,
            volumes=volumes,
            secrets=secrets,
            install_jupyter=install_jupyter,
            gpu=gpu,
        )
        self.open_browser = open_browser
        self.sb_timeout = sb_timeout
        self.wait_for_confirmation = wait_for_confirmation
        self.status_checker = None
        self.stop_event = threading.Event()
        self._cleanup_lock = threading.Lock()
        self._cleaned_up = False

        self._prepare_sb_params()

        _active_sandboxes.add(self)
        if not JupyterSandbox._cleanup_registered:
            atexit.register(self._cleanup_all)
            JupyterSandbox._cleanup_registered = True

    def _prepare_sb_params(self) -> SandboxParams:
        try:
            if not self.params.app.name:
                raise ValueError(
                    "app.name is undefined, App must be created with a valid name before creating a sandbox.")
            app = modal.App.lookup(self.params.app.name)
        except Exception as e:
            print(
                f"Error looking up the app '{self.params.app.name}'. "
                f"Ensure the app exists and is accessible.")
            raise e

        image = self.params.image
        if self.params.install_jupyter:
            image = image.uv_pip_install("jupyterlab")

        self.sb_params = SandboxParams(
            app=app,
            image=image,
            volumes=cast_volumes(self.params.volumes, target="sandbox"),
            secrets=self.params.secrets
        )
        return self.sb_params

    def create_sandbox(self):
        self.token = secrets.token_urlsafe(13)
        token_secret = modal.Secret.from_dict({"JUPYTER_TOKEN": self.token})
        app_secrets = add_secret(self.sb_params.secrets or [], token_secret)

        print("🏖️  Creating sandbox")
        try:
            with modal.enable_output():
                sandbox = modal.Sandbox.create(
                    "jupyter",
                    "lab",
                    "--no-browser",
                    "--allow-root",
                    "--ip=0.0.0.0",
                    f"--port={JUPYTER_PORT}",
                    "--LabApp.allow_origin='*'",
                    "--LabApp.allow_remote_access=1",
                    encrypted_ports=[JUPYTER_PORT],
                    secrets=app_secrets,
                    volumes=self.sb_params.volumes,
                    timeout=self.sb_timeout,
                    image=self.sb_params.image,
                    app=self.sb_params.app,
                    gpu=self.params.gpu,
                )

            print(f"🏖️  Sandbox ID: {sandbox.object_id}")

            if self.wait_for_confirmation:
                input("Press Enter to continue once you have confirmed the sandbox is ready...")

            self.sb = sandbox
            self.tunnel = sandbox.tunnels()[JUPYTER_PORT]
            self.url = f"{self.tunnel.url}/?token={self.token}"
            print(f"🏖️  Jupyter notebook is running at: {self.url}")

            return self.sb, self.tunnel
        except Exception as e:
            print(f"🏖️  Failed to create sandbox: {e}")
            # Clean up partial state
            self.sb = None
            self.tunnel = None
            self.token = None
            self.url = None
            raise

    def is_jupyter_up(self):
        # https://jupyter-server.readthedocs.io/en/latest/developers/rest-api.html
        if self.tunnel is None or self.token is None:
            return False

        try:
            response = urllib.request.urlopen(
                f"{self.tunnel.url}/api/status?token={self.token}",
                timeout=10
            )
            if response.getcode() == 200:
                data = json.loads(response.read().decode())
                return data.get("started", False)
        except Exception as e:
            # Only log errors that aren't connection-related during startup
            pass
        return False

    def start(self):
        if self.sb is not None and self.sb.poll() is None:
            print("🏖️  Sandbox is already running.")
            return

        try:
            self.create_sandbox()
        except Exception as e:
            print(f"🏖️  Failed to start sandbox: {e}")
            return

        if self.sb is None or self.tunnel is None:
            print("🏖️  Sandbox or tunnel not properly initialized.")
            return

        # Reset stop event for new sandbox
        self.stop_event.clear()

        start_time = time.time()
        jupyter_started = False
        while time.time() - start_time < STARTUP_TIMEOUT:
            if self.is_jupyter_up():
                self.status_checker = threading.Thread(
                    target=self.check_status,
                    daemon=True
                )
                self.status_checker.start()
                print("🏖️  Jupyter is up and running!")
                print("🏖️  To end the session, run `sandbox.stop()`")
                jupyter_started = True
                break
            time.sleep(1)

        if not jupyter_started:
            print("🏖️  Timed out waiting for Jupyter to start.")
            print("🏖️  Cleaning up sandbox...")
            self.stop()
            return

        if sys.flags.interactive:
            print("🏖️  Run .stop() to terminate the sandbox when done.")
        else:
            print("🏖️  Make sure sandbox is stopped when done to avoid extra charges.")

    def stop(self):
        with self._cleanup_lock:
            if self._cleaned_up:
                return

            if self.sb is None:
                print("🏖️  No active sandbox to terminate.")
                self._cleaned_up = True
                return

            # Signal status checker to stop
            self.stop_event.set()

            # Wait for status checker thread to finish
            if self.status_checker is not None and self.status_checker.is_alive():
                self.status_checker.join(timeout=CHECK_INTERVAL + 5)
                if self.status_checker.is_alive():
                    print("🏖️  Warning: Status checker thread did not stop cleanly.")
                self.status_checker = None

            print("🏖️  Terminating sandbox...")
            try:
                self.sb.terminate()
                start_time = time.time()
                while time.time() - start_time < STARTUP_TIMEOUT:
                    if self.sb.poll() is not None:
                        break
                    time.sleep(1)
                else:
                    print("🏖️  Warning: Sandbox termination timed out.")
            except Exception as e:
                print(f"🏖️  Error during sandbox termination: {e}")
            finally:
                self.sb = None
                self.tunnel = None
                self.token = None
                self.url = None
                self._cleaned_up = True
                print("🏖️  Sandbox terminated.")

    def check_status(self):
        """Background thread that monitors sandbox and Jupyter status."""
        while not self.stop_event.is_set():
            try:
                if self.sb is None:
                    return

                status = self.sb.poll()
                if status is not None:
                    print(
                        f"🏖️  Sandbox has terminated with exit code {status}.")
                    self.stop_event.set()
                    return

                if not self.is_jupyter_up():
                    print("🏖️  Warning: Jupyter server is not responding.")
                    # Continue checking - might be temporary

            except Exception as e:
                print(f"🏖️  Error in status checker: {e}")
                # Continue checking despite errors

            # Use wait instead of sleep so we can interrupt quickly
            self.stop_event.wait(timeout=CHECK_INTERVAL)

    @staticmethod
    def _cleanup_all():
        for sb in list(_active_sandboxes):
            try:
                sb.stop()
            except:
                pass

    def __enter__(self):
        """Context manager support."""
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager support."""
        self.stop()
        return False

    def __del__(self):
        """Cleanup on garbage collection - best effort only."""
        # Avoid complex cleanup in __del__ as it's unreliable
        # Use context manager or explicit stop() instead
        if hasattr(self, 'sb') and self.sb is not None and not getattr(self, '_cleaned_up', False):
            try:
                if hasattr(self, 'stop_event'):
                    self.stop_event.set()
                self.sb.terminate()
                # Don't wait for threads in __del__ - too risky
            except:
                pass  # Silently fail in destructor


def _setup_signal_handlers():
    """Setup handlers for interrupt signals."""
    def signal_handler(signum, frame):
        print(f"\n🏖️  Received signal {signum}, cleaning up...")
        _cleanup_all_sandboxes()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

if not hasattr(JupyterSandbox, '_signals_registered'):
    _setup_signal_handlers()
    JupyterSandbox._signals_registered = True # type: ignore


def add_secret(seq: Sequence[modal.Secret], elem: modal.Secret) -> Sequence[modal.Secret]:
    return list(seq) + [elem]  # returns a new sequence (list)


def _cleanup_all_sandboxes():
    """Called automatically when Python exits."""
    print("🏖️  Python is exiting, cleaning up sandboxes...")
    for sandbox in list(_active_sandboxes):
        try:
            if sandbox.sb is not None:
                sandbox.stop()
        except Exception as e:
            print(f"🏖️  Error during exit cleanup: {e}")


def launch_image(
    registry_name: str,
    app_name: Optional[str] = None,
    add_python: Optional[str] = None,
    volumes: ModalVolumeDict = {},
    secrets: Sequence[modal.Secret] = [],
    gpu: Optional[str] = None,
) -> JupyterSandbox:
    """Launch a Jupyter sandbox from a Docker registry image.

    Args:
        registry_name: Docker registry image name
        app_name: Optional name for the Modal app (defaults to image name)
        add_python: Optional Python version to add to the image

    Returns:
        JupyterSandbox instance with the notebook running
    """
    app_name = app_name or registry_name.split("/")[-1].split(":")[0]
    image = modal.Image.from_registry(registry_name, add_python=add_python)
    jsp = JupyterSandbox(
        image=image,
        app_name=app_name,
        volumes=volumes,
        secrets=secrets,
        gpu=gpu,
    )
    jsp.start()
    return jsp
