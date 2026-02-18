"""
SandboxTaskRunner - A class for managing persistent tasks in Modal Sandboxes.

This module provides a task runner that keeps tasks alive in a Modal sandbox,
automatically restarting them when they finish, similar to a process supervisor.
"""

# region === Imports ===
import atexit
import signal
import sys
import threading
import time
import weakref
from dataclasses import dataclass, field
from queue import Empty, Queue
from typing import Any, Optional, Union

import modal
from modal.container_process import ContainerProcess as _ContainerProcess
from modal.io_streams import StreamReader as _StreamReader
from pydantic import BaseModel, ConfigDict

from .helpers.volumes import T_SANDBOX_VOLUMES

# endregion

ContainerProcess = _ContainerProcess[str]
StreamReader = _StreamReader[str]
PIPE = modal.stream_type.StreamType.PIPE

DEFAULT_TIMEOUT_SEC = 12 * 60 * 60
DEFAULT_IDLE_TIMEOUT_SEC = 60

# region === Global Sandbox Registry & Cleanup ===

_active_runners: weakref.WeakSet = weakref.WeakSet()
_cleanup_initialized = False


def _register_cleanup():
    global _cleanup_initialized
    if _cleanup_initialized:
        return

    def handler(signum=None, frame=None):
        for runner in list(_active_runners):
            try:
                with runner._cleaned_up_lock:
                    if runner._cleaned_up:
                        continue
                    runner.shutdown(timeout=2.0)
            except (RuntimeError, TypeError):
                # Suppress errors that occur during interpreter shutdown
                # (e.g., "cannot schedule new futures after shutdown",
                # "can't create new thread at interpreter shutdown")
                pass
            except Exception:
                pass  # Suppress all other errors during cleanup
            try:
                if runner._sandbox is not None and runner._sandbox.poll() is None:
                    runner._sandbox.terminate()
            except Exception:
                pass
        if signum:
            sys.exit(0)

    try:
        signal.signal(signal.SIGINT, handler)
        signal.signal(signal.SIGTERM, handler)
        atexit.register(handler)
        _cleanup_initialized = True
    except ValueError:
        # Signals can only be registered in the main thread
        pass

# endregion

# region === Public Classes ===


class SandboxConfig(BaseModel):
    """
    Configuration for Modal sandbox execution environment.
    This class defines the configuration parameters for creating
    a Modal sandbox, including compute resources, environment settings, and execution options.
    Attributes:
        args (list[str]): Command-line arguments to pass to the sandbox. Defaults to empty list.
        name (Optional[str]): Name identifier for the sandbox. Unique within an app. Defaults to None.
        image (Optional[modal.image.Image]): Modal image to use for the sandbox environment. Defaults to None.
        secrets (Optional[list[modal.secret.Secret]]): Secrets to inject into the Sandbox as environment variables. Defaults to None.
        timeout (int): Maximum lifetime of the sandbox in seconds. Defaults to DEFAULT_TIMEOUT_SEC.
        idle_timeout (Optional[int]): Time in seconds before idle sandbox terminates. Defaults to DEFAULT_IDLE_TIMEOUT_SEC.
        workdir (Optional[str]): Working directory inside the sandbox. Defaults to None.
        gpu (Optional[str]): GPU specification for the sandbox (e.g., "T4", "A100"). Defaults to None.
        cloud (Optional[str]): Cloud provider preference for sandbox execution. Defaults to None.
        region (Optional[list[str]]): List of preferred regions for sandbox deployment. Defaults to None.
        cpu (Union[float, tuple[float, float], None]): Specify, in fractional CPU cores, how many CPU cores to request. Or, pass (request, limit) to additionally specify a hard limit in fractional CPU cores. Defaults to None.
        memory (Union[int, tuple[int, int], None]): Specify, in MiB, a memory request which is the minimum memory required. Or, pass (request, limit) to additionally specify a hard limit in MiB. Defaults to None.
        volumes (T_SANDBOX_VOLUMES): Dictionary mapping mount path to Modal volume objects. Defaults to empty dict.
        experimental_options (Optional[dict[str, bool]]): Experimental feature flags. Defaults to None.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)

    args: list[str] = []
    name: Optional[str] = None
    image: Optional[modal.image.Image] = None
    secrets: Optional[list[modal.secret.Secret]] = None
    timeout: int = DEFAULT_TIMEOUT_SEC
    idle_timeout: Optional[int] = DEFAULT_IDLE_TIMEOUT_SEC
    workdir: Optional[str] = None
    gpu: Optional[str] = None
    cloud: Optional[str] = None
    region: Optional[list[str]] = None
    cpu: Union[float, tuple[float, float], None] = None
    memory: Union[int, tuple[int, int], None] = None
    volumes: T_SANDBOX_VOLUMES = {}
    experimental_options: Optional[dict[str, bool]] = None


class PortConfig(BaseModel):
    port: int
    encrypted: bool = True

# endregion

# region === Internal Classes and Helpers ===


@dataclass
class TaskOutput:
    """Container for task output streams."""
    stdout_queue = Queue()
    stderr_queue = Queue()
    stdout: str = ""
    stderr: str = ""
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def append_stdout(self, text: str):
        """Thread-safe append to stdout."""
        self.stdout_queue.put(text)

    def append_stderr(self, text: str):
        """Thread-safe append to stderr."""
        self.stderr_queue.put(text)

    def get_snapshot(self) -> tuple[str, str]:
        """Get a thread-safe snapshot of current output."""
        while not self.stdout_queue.empty():
            try:
                chunk = self.stdout_queue.get_nowait()
                self.stdout += chunk
            except Empty:
                break

        while not self.stderr_queue.empty():
            try:
                chunk = self.stderr_queue.get_nowait()
                self.stderr += chunk
            except Empty:
                break

        return self.stdout, self.stderr


@dataclass
class TaskState:
    """Internal state for a managed task."""
    name: str
    command: list[str]
    max_restarts: Optional[int] = None
    restart_count: int = 0
    running: bool = False
    process: Optional[ContainerProcess] = None
    output: TaskOutput = field(default_factory=TaskOutput)
    _stdout_thread: Optional[threading.Thread] = None
    _stderr_thread: Optional[threading.Thread] = None


def safe_poll(p: Union[ContainerProcess, modal.Sandbox, None]) -> Optional[int]:
    """Safely poll the return code of a ContainerProcess or Sandbox."""
    if p is None:
        return -1
    try:
        return p.poll()
    except Exception:
        return -2

# endregion

# region === SandboxTaskRunner Class ===


class SandboxTaskRunner:
    """
    Manages persistent tasks in a Modal Sandbox.

    This class creates a Modal sandbox and allows you to run tasks that are
    automatically restarted when they finish, similar to a process supervisor.

    Example:
        >>> config = SandboxConfig(image=modal.Image.debian_slim())
        >>> runner = SandboxTaskRunner(config)
        >>> runner.add_task("server", ["python", "-m", "http.server", "8080"])
        >>> runner.start_task("server")
        >>> # ... task runs and restarts if it exits
        >>> runner.stop_task("server")
        >>> runner.shutdown()
    """

    def __init__(
        self,
        sandbox_config: SandboxConfig,
        port_config: Optional[PortConfig] = None,
        app: Optional[modal.App] = None,
        shutdown_sb_on_max_retries: bool = True,
    ):
        """
        Initialize the SandboxTaskRunner.

        Args:
            sandbox_config: Configuration for the Modal sandbox.
            port_config: Optional configuration for port exposure.
            app: Modal App to associate with the sandbox. If not provided,
                 creates or looks up a default app.
        """
        self._config = sandbox_config
        self._port_config = port_config
        self._shutdown_sb_on_max_retries = shutdown_sb_on_max_retries
        self._tasks: dict[str, TaskState] = {}
        self._lock = threading.Lock()
        self._cleaned_up = False
        self._cleaned_up_lock = threading.RLock()
        self._shutdown_event = threading.Event()
        self._sandbox: Optional[modal.Sandbox] = None
        self._tunnel_info: Optional[dict] = None
        self._sandbox_monitor_thread: Optional[threading.Thread] = None

        # Get or create the app
        if app is None:
            app = modal.App.lookup("sandbox-task-runner",
                                   create_if_missing=True)
        self._app = app

        # Create the sandbox
        self._create_sandbox()

        # Start the sandbox monitor thread
        self._start_sandbox_monitor()

        # Register for global cleanup
        _active_runners.add(self)
        _register_cleanup()

    def _create_sandbox(self):
        """Create the Modal sandbox with the configured settings."""
        create_kwargs = self._parse_sandbox_config()

        # Create the sandbox
        with modal.enable_output():
            if self._config.args:
                self._sandbox = modal.Sandbox.create(
                    *self._config.args, **create_kwargs)
            else:
                # Create sandbox without args
                self._sandbox = modal.Sandbox.create(**create_kwargs)

        # Get tunnel info if port is configured
        if self._port_config:
            try:
                tunnels = self._sandbox.tunnels(timeout=30)
                if self._port_config.port in tunnels:
                    tunnel = tunnels[self._port_config.port]
                    if self._port_config.encrypted:
                        self._tunnel_info = {
                            "port": self._port_config.port,
                            "encrypted": True,
                            "url": tunnel.url,
                            "host": None,
                            "external_port": None,
                        }
                    else:
                        tcp_socket = tunnel.tcp_socket
                        self._tunnel_info = {
                            "port": self._port_config.port,
                            "encrypted": False,
                            "url": None,
                            "host": tcp_socket[0],
                            "external_port": tcp_socket[1],
                        }
            except Exception as e:
                print(f"Warning: Could not get tunnel info: {e}")

    def _parse_sandbox_config(self) -> dict[str, Any]:
        """Parse the sandbox configuration into a dictionary (kwargs)."""
        create_kwargs = {
            "app": self._app,
            "timeout": self._config.timeout,
        }

        # Add optional arguments
        if self._config.args:
            # Pass args as positional arguments to create()
            pass  # Will be handled separately

        if self._config.name:
            create_kwargs["name"] = self._config.name

        if self._config.image:
            create_kwargs["image"] = self._config.image

        if self._config.secrets:
            create_kwargs["secrets"] = self._config.secrets

        if self._config.idle_timeout is not None:
            create_kwargs["idle_timeout"] = self._config.idle_timeout

        if self._config.workdir:
            create_kwargs["workdir"] = self._config.workdir

        if self._config.gpu:
            create_kwargs["gpu"] = self._config.gpu

        if self._config.cloud:
            create_kwargs["cloud"] = self._config.cloud

        if self._config.region:
            create_kwargs["region"] = self._config.region

        if self._config.cpu is not None:
            create_kwargs["cpu"] = self._config.cpu

        if self._config.memory is not None:
            create_kwargs["memory"] = self._config.memory

        if self._config.volumes:
            create_kwargs["volumes"] = self._config.volumes

        if self._config.experimental_options:
            create_kwargs["experimental_options"] = self._config.experimental_options

        # Handle port exposure
        if self._port_config:
            if self._port_config.encrypted:
                create_kwargs["encrypted_ports"] = [self._port_config.port]
            else:
                create_kwargs["unencrypted_ports"] = [self._port_config.port]

        return create_kwargs

    def _start_sandbox_monitor(self):
        """Start a background thread to monitor sandbox health."""
        poll_interval = max(self._config.timeout / 3, 1.0)  # At least 1 second
        self._sandbox_monitor_thread = threading.Thread(
            target=self._sandbox_monitor_loop,
            args=(poll_interval,),
            daemon=True,
        )
        self._sandbox_monitor_thread.start()

    def _sandbox_monitor_loop(self, poll_interval: float):
        """
        Monitor the sandbox and notify if it exits unexpectedly.

        Args:
            poll_interval: How often to poll the sandbox status (in seconds).
        """
        while not self._shutdown_event.is_set():
            # Wait for the poll interval, but check shutdown event periodically
            if self._shutdown_event.wait(timeout=poll_interval):
                # Shutdown was requested, exit the monitor loop
                return

            # Check if sandbox has exited
            if self._sandbox is None:
                return

            exit_code = safe_poll(self._sandbox)
            if exit_code is not None:
                # Sandbox has exited unexpectedly
                print(f"[SandboxTaskRunner] Sandbox exited with code {exit_code}")

                # Stop all running tasks
                with self._lock:
                    task_names = list(self._tasks.keys())

                for name in task_names:
                    try:
                        task = self._tasks.get(name)
                        if task and task.running:
                            print(f"[SandboxTaskRunner] Terminating task '{name}' due to sandbox exit")
                            task.running = False
                    except Exception as e:
                        print(f"[SandboxTaskRunner] Error stopping task '{name}': {e}")

                # Trigger shutdown
                self._shutdown_event.set()
                return

    @property
    def sandbox(self) -> Optional[modal.Sandbox]:
        """Get the underlying Modal Sandbox object."""
        return self._sandbox

    @property
    def url(self) -> Optional[str]:
        """
        Get the URL for accessing the exposed port (encrypted ports only).

        Returns:
            The HTTPS URL if an encrypted port is configured, None otherwise.
        """
        if self._tunnel_info and self._tunnel_info.get("encrypted"):
            return self._tunnel_info.get("url")
        return None

    @property
    def host(self) -> Optional[str]:
        """
        Get the host for accessing the exposed port (unencrypted ports only).

        Returns:
            The host address if an unencrypted port is configured, None otherwise.
        """
        if self._tunnel_info and not self._tunnel_info.get("encrypted"):
            return self._tunnel_info.get("host")
        return None

    @property
    def external_port(self) -> Optional[int]:
        """
        Get the external port for accessing the exposed port (unencrypted ports only).

        Returns:
            The external port number if an unencrypted port is configured, None otherwise.
        """
        if self._tunnel_info and not self._tunnel_info.get("encrypted"):
            return self._tunnel_info.get("external_port")
        return None

    def add_task(
        self,
        name: str,
        command: list[str],
        max_restarts: Optional[int] = None,
    ):
        """
        Add a task to be managed by the runner.

        Args:
            name: Unique name for the task.
            command: Command to run as a list of strings.
            max_restarts: Maximum number of restarts before shutting down the sandbox.
                         If None, the task will restart indefinitely.

        Raises:
            ValueError: If a task with the same name already exists.
        """
        with self._lock:
            if name in self._tasks:
                raise ValueError(f"Task '{name}' already exists")

            self._tasks[name] = TaskState(
                name=name,
                command=command,
                max_restarts=max_restarts,
            )

    def remove_task(self, name: str):
        """
        Remove a task from the runner.

        Args:
            name: Name of the task to remove.

        Raises:
            ValueError: If the task doesn't exist.
            RuntimeError: If the task is currently running.
        """
        with self._lock:
            if name not in self._tasks:
                raise ValueError(f"Task '{name}' not found")

            task = self._tasks[name]
            if task.running:
                raise RuntimeError(
                    f"Cannot remove running task '{name}'. Stop it first.")

            del self._tasks[name]

    def _read_stream(self, stream: StreamReader, append_func, stop_event: threading.Event, debug: bool = False):
        """Read from a stream and append to output buffer."""
        if debug:
            print(f"[DEBUG] Stream reader started")
        try:
            for chunk in stream:
                if debug:
                    print(f"[DEBUG] Got chunk: {repr(chunk)}")
                if stop_event.is_set():
                    break
                append_func(chunk)
            if debug:
                print(f"[DEBUG] Stream iteration finished")
        except Exception as e:
            if debug:
                print(f"[DEBUG] Stream exception: {e}")

    def _run_task_loop(self, task: TaskState):
        """Internal loop that runs a task and restarts it when it finishes."""
        if self._sandbox is None:
            raise RuntimeError("Sandbox has not been created")

        while not self._shutdown_event.is_set() and task.running:
            # Check if we've exceeded max restarts
            if task.max_restarts is not None and task.restart_count > task.max_restarts:
                print(
                    f"Task '{task.name}' exceeded max restarts ({task.max_restarts}).")
                if self._shutdown_sb_on_max_retries:
                    print("Shutting down sandbox.")
                    self.shutdown()
                return

            try:
                # Execute the command
                command = [
                    "bash",
                    "-c",
                    " ".join(task.command),
                ]
                print(f"Running command: {command}")
                task.process = self._sandbox.exec(
                    *command,
                    stdout=PIPE,
                    stderr=PIPE,
                    text=True,  # Encode output as text
                    # -1 means unbuffered, 1 means line-buffered (only available if `text=True`).
                    bufsize=1,
                    pty=True,  # Enable a PTY for the command
                )

                # Create stop event for stream readers
                stop_event = threading.Event()

                # Start threads to read stdout and stderr
                task._stdout_thread = threading.Thread(
                    target=self._read_stream,
                    args=(task.process.stdout,
                          task.output.append_stdout, stop_event),
                    daemon=True,
                )
                task._stderr_thread = threading.Thread(
                    target=self._read_stream,
                    args=(task.process.stderr,
                          task.output.append_stderr, stop_event),
                    daemon=True,
                )

                task._stdout_thread.start()
                task._stderr_thread.start()

                # Wait for process to finish
                while safe_poll(task.process) is None:
                    if self._shutdown_event.wait(timeout=0.5):
                        # Shutdown requested
                        stop_event.set()
                        return
                    if not task.running:
                        # Task was stopped
                        stop_event.set()
                        return

                # Process finished naturally
                stop_event.set()

                # Wait for stream threads to finish
                if task._stdout_thread:
                    task._stdout_thread.join(timeout=2.0)
                if task._stderr_thread:
                    task._stderr_thread.join(timeout=2.0)

                # Increment restart count and loop to restart
                task.restart_count += 1

            except Exception as e:
                print(f"Error running task '{task.name}': {e}")
                task.restart_count += 1
                # Brief delay before retrying
                if self._shutdown_event.wait(timeout=1.0):
                    return

        task.process = None

    def start_task(self, name: str):
        """
        Start a task.

        Args:
            name: Name of the task to start.

        Raises:
            ValueError: If the task doesn't exist.
            RuntimeError: If the sandbox has been shut down.
        """
        if self._sandbox is None:
            raise RuntimeError("Sandbox has been shut down")

        with self._lock:
            if name not in self._tasks:
                raise ValueError(f"Task '{name}' not found")

            task = self._tasks[name]

            if task.running:
                return  # Already running

            task.running = True
            task.restart_count = 0

            # Start the task loop in a background thread
            thread = threading.Thread(
                target=self._run_task_loop,
                args=(task,),
                daemon=True,
            )
            thread.start()

    def stop_task(self, name: str, timeout: float = 10.0):
        """
        Stop a running task.

        Args:
            name: Name of the task to stop.
            timeout: Maximum time to wait for the task to stop.

        Raises:
            ValueError: If the task doesn't exist.
        """
        with self._lock:
            if name not in self._tasks:
                raise ValueError(f"Task '{name}' not found")

            task = self._tasks[name]

            if not task.running:
                return  # Already stopped

            task.running = False

        threads_to_wait = []
        if task._stdout_thread and task._stdout_thread.is_alive():
            threads_to_wait.append(task._stdout_thread)

        if task._stderr_thread and task._stderr_thread.is_alive():
            threads_to_wait.append(task._stderr_thread)

        # Wait for threads to finish with timeout
        remaining_timeout = timeout

        for thread in threads_to_wait:
            if remaining_timeout <= 0:
                break

            start_time = time.monotonic()
            thread.join(timeout=remaining_timeout)
            elapsed = time.monotonic() - start_time
            remaining_timeout -= elapsed

    def get_output(self, name: str) -> tuple[str, str]:
        """
        Get the current output of a task.

        This method returns a non-blocking snapshot of all stdout and stderr
        output captured so far from the task.

        Args:
            name: Name of the task.

        Returns:
            A tuple of (stdout, stderr) strings.

        Raises:
            ValueError: If the task doesn't exist.
        """
        with self._lock:
            if name not in self._tasks:
                raise ValueError(f"Task '{name}' not found")

            task = self._tasks[name]
            return task.output.get_snapshot()

    def get_task_info(self, name: str) -> dict:
        """
        Get information about a task.

        Args:
            name: Name of the task.

        Returns:
            Dictionary with task information including:
            - running: Whether the task is currently running
            - restart_count: Number of times the task has restarted
            - max_restarts: Maximum restarts before shutdown (None = unlimited)
            - command: The command being run

        Raises:
            ValueError: If the task doesn't exist.
        """
        with self._lock:
            if name not in self._tasks:
                raise ValueError(f"Task '{name}' not found")

            task = self._tasks[name]
            return {
                "running": task.running,
                "restart_count": task.restart_count,
                "max_restarts": task.max_restarts,
                "command": task.command,
            }

    def list_tasks(self) -> list[str]:
        """
        List all registered task names.

        Returns:
            List of task names.
        """
        with self._lock:
            return list(self._tasks.keys())

    def shutdown(self, timeout: float = 10.0):
        """
        Shut down the sandbox and stop all tasks.

        Args:
            timeout: Maximum time to wait for tasks to stop.
        """
        self._shutdown_event.set()

        # Wait for monitor thread to finish
        if self._sandbox_monitor_thread and self._sandbox_monitor_thread.is_alive():
            self._sandbox_monitor_thread.join(timeout=1.0)

        # Collect running task threads
        task_threads = []

        with self._cleaned_up_lock:
            if self._cleaned_up:
                return

            for task in self._tasks.values():
                task.running = False

                # Collect stdout/stderr reader threads
                if task._stdout_thread and task._stdout_thread.is_alive():
                    task_threads.append(task._stdout_thread)

                if task._stderr_thread and task._stderr_thread.is_alive():
                    task_threads.append(task._stderr_thread)

            # Wait for all task threads to finish with timeout (synchronous to avoid
            # creating new threads during interpreter shutdown)
            remaining_timeout = timeout
            for thread in task_threads:
                if remaining_timeout <= 0:
                    break
                start_time = time.monotonic()
                try:
                    thread.join(timeout=min(remaining_timeout, 0.5))
                except Exception:
                    pass  # Ignore errors during shutdown
                elapsed = time.monotonic() - start_time
                remaining_timeout -= elapsed

            # Terminate the sandbox
            if self._sandbox is not None and self._sandbox.poll() is None:
                try:
                    self._sandbox.terminate()
                except Exception as e:
                    print(f"Error terminating sandbox: {e}")
                self._sandbox = None

            self._cleaned_up = True

    @property
    def is_running(self) -> bool:
        """Check if the sandbox is still running."""
        return self._sandbox is not None and not self._shutdown_event.is_set()

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - ensures sandbox is shut down."""
        with self._cleaned_up_lock:
            if self._cleaned_up:
                return
        try:
            self.shutdown()
        except Exception:
            pass
        return False

    def __del__(self):
        """Destructor to ensure sandbox is shut down."""
        with self._cleaned_up_lock:
            if self._cleaned_up:
                return
        try:
            self.shutdown(timeout=1.0)
        except Exception:
            pass
        finally:
            if self._sandbox is not None:
                try:
                    self._sandbox.terminate()
                except Exception:
                    pass
# endregion


# region === Example Usage ===
if __name__ == "__main__":
    import time

    # Create configuration
    config = SandboxConfig(
        image=modal.Image.debian_slim(),
        timeout=600,
    )

    # Create port config for exposing port 8080
    port_config = PortConfig(port=8080, encrypted=True)

    # Create the runner
    with SandboxTaskRunner(config, port_config) as runner:
        print(f"Sandbox URL: {runner.url}")

        # Add a task that echoes and sleeps
        runner.add_task(
            name="echo_loop",
            command=["bash", "-c",
                     "for i in $(seq 1 5); do echo 'Hello $i'; sleep 1; done"],
            max_restarts=3,
        )

        # Start the task
        runner.start_task("echo_loop")

        # Let it run for a while
        for _ in range(10):
            time.sleep(2)
            stdout, stderr = runner.get_output("echo_loop")
            info = runner.get_task_info("echo_loop")
            print(f"Restart count: {info['restart_count']}")
            print(f"Output so far:\n{stdout}")

        # Stop the task
        runner.stop_task("echo_loop")
        print("Task stopped")

    print("Sandbox shut down")

# endregion
