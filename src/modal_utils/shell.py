import shlex

import modal
from modal.cli.utils import is_tty
from modal.runner import interactive_shell


def shell(
    image: modal.Image,
    *,
    app: modal.App | None = None,
    cpu: int | None = None,
    gpu: str | None = None,
    memory: int | None = None,
    secrets: list[modal.Secret] | None = None,
    env: dict[str, str | None] | dict[str, str] | None = None,
    cmd: str = "bash",
    timeout: int = 3600,
    volumes: dict[str, modal.Volume] | None = None,
    pty: bool | None = None,
):
    app = app or modal.App("modal shell")
    cmds = shlex.split(f'/bin/bash -c "{cmd}"')
    if pty is None:
        pty = is_tty()
    if env is not None:
        secrets = secrets or []
        envs: dict[str, str | None] = {**env}
        secrets.append(modal.Secret.from_dict(envs))

    interactive_shell(
        app,
        cmds=cmds,
        timeout=timeout,
        image=image,
        cpu=cpu,
        memory=memory,
        gpu=gpu,
        volumes=volumes,
        secrets=secrets,
        pty=pty,
    )
