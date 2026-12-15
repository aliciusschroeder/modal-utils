import modal


def install_multiple(
    image: modal.Image,
    *,
    apt_build_tools_and_compilers: bool = True,
    apt_runtime_and_system_libs: bool = True,
    apt_network_and_data_transfer: bool = True,
    uv: bool = True,
    uv_default_python: str | None = None,
) -> modal.Image:
    if apt_build_tools_and_compilers:
        image = apt_install_build_tools_and_compilers(image)
    if apt_runtime_and_system_libs:
        image = apt_install_runtime_and_system_libs(image)
    if apt_network_and_data_transfer:
        image = apt_install_network_and_data_transfer(image)
    if uv:
        image = install_uv(image, set_default_python=uv_default_python)

    image = image.shell(["/bin/bash", "-l", "-c"]).entrypoint([]).cmd([])

    return image


def apt_install_build_tools_and_compilers(image: modal.Image) -> modal.Image:
    return image.apt_install(
        "git",
        "curl",
        "build-essential",
        "gcc",
        "g++",
        "clang",
        "cmake",
        "ninja-build",
        "pkg-config",
        "ccache",
    )


def apt_install_runtime_and_system_libs(image: modal.Image) -> modal.Image:
    return image.apt_install(
        "libglib2.0-0",
        "libcurl4-openssl-dev",
        "libzmq3-dev",
        "libmimalloc2.0",
        "libopenmpi-dev",
        "libgomp1",
        "libssl-dev",
        "libgl1",
        "libsm6",
        "libxext6",
        "libxrender-dev",
        "libgl1",
        "libglx-mesa0",
    )


def apt_install_network_and_data_transfer(image: modal.Image) -> modal.Image:
    return image.apt_install(
        "git",
        "curl",
        "wget",
        "rsync",
        "unzip",
        "tar",
        "ca-certificates",
        "gnupg",
        "sudo",
    ).run_commands(
        "curl -s https://packagecloud.io/install/repositories/github/git-lfs/script.deb.sh | bash"
    )


def install_uv(
    image: modal.Image,
    *,
    set_default_python: str | None = None,
) -> modal.Image:
    image = image.run_commands(
        "curl -LsSf https://astral.sh/uv/install.sh | sh",
    )
    if set_default_python is not None:
        image = image.run_commands(
            f"/root/.local/bin/uv python install {set_default_python} --default",
        )
    return image.dockerfile_commands("ENV PATH=/root/.local/bin:$PATH").run_commands("""SCRIPTS_PATH=$(python -c 'import sysconfig; print(sysconfig.get_path("scripts"))') && \
echo export PATH="$SCRIPTS_PATH:\\$PATH" >> ~/.bashrc""")
