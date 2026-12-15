import modal


def _add_cf_on_modal(
    url: str,
    output_path: str,
    command_path: str,
    command_name: str,
    tunnel_port_env_var: str,
    url_file_path: str,
):
    def dl_cloudflared(
        url: str,
        output_path: str,
    ):
        import os
        import shutil
        import urllib.error
        import urllib.request

        with (
            urllib.request.urlopen(url) as response,
            open(output_path, "wb") as out_file,
        ):
            if response.getcode() == 200:
                shutil.copyfileobj(response, out_file)
            else:
                raise urllib.error.HTTPError(
                    url,
                    response.getcode(),
                    "Failed to download cloudflared",
                    response.headers,
                    None,
                )
        os.chmod(output_path, 0o755)

    def add_command(
        command_path: str,
        command_name: str,
        output_path: str,
        tunnel_port_env_var: str,
        url_file_path: str,
    ):
        import os

        command_script = f"""#!/bin/sh
if [ -z "${tunnel_port_env_var}" ]; then
    echo "Error: {tunnel_port_env_var} environment variable is not set"
    exit 1
fi
if [ -f {url_file_path} ]; then
    echo "Cloudflared tunneling port ${tunnel_port_env_var} to $(cat {url_file_path})"
else
    if [ -f /tmp/cf-starting-up ]; then
        echo "Cloudflared tunnel is starting up, please wait..."
    fi
fi

if [ ! -f /tmp/cf-starting-up ]; then
    echo "Starting cloudflared tunnel..."
    nohup {output_path} tunnel --url http://localhost:${tunnel_port_env_var} --metrics localhost:2000 > /dev/null 2>&1 &
    echo "Cloudflared tunnel started on port ${tunnel_port_env_var}"
    echo "Waiting for cloudflared tunnel URL..."
    for i in $(seq 1 30); do
        if curl -s http://localhost:2000/quicktunnel >/tmp/cf-response.txt 2>/dev/null; then
            hostname=$(grep -o '"hostname":"[^"]*"' /tmp/cf-response.txt | cut -d'"' -f4)
            if [ -n "$hostname" ]; then
                echo "https://$hostname" >{url_file_path}
                echo "Tunnel URL: https://$hostname"
                break
            fi
        fi
        sleep 1
    done
fi

if [ ! -f {url_file_path} ]; then
    rm -f /tmp/cf-starting-up
    echo "Warning: Failed to retrieve cloudflared tunnel URL after 30 seconds"
fi
exec "$@"
""".replace("\r", "")

        full_command_path = os.path.join(command_path, command_name)
        with open(full_command_path, "w") as f:
            f.write(command_script)
        os.chmod(full_command_path, 0o755)

    dl_cloudflared(url, output_path)
    add_command(
        command_path,
        command_name,
        output_path,
        tunnel_port_env_var,
        url_file_path,
    )


def use_cf_tunnel(
    image: modal.Image,
    url: str = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
    output_path: str = "/cloudflared",
    command_path: str = "/usr/bin/",
    command_name: str = "cf-tunnel",
    tunnel_port_env_var: str = "TUNNEL_PORT",
    tunnel_port: int = 8080,
    url_file_path: str = "/cf-hostname.txt",
) -> "modal.Image":
    """Add the Cloudflare Tunnel client to a Modal Image."""

    image = image.run_function(
        _add_cf_on_modal,
        kwargs={
            "url": url,
            "output_path": output_path,
            "command_path": command_path,
            "command_name": command_name,
            "tunnel_port_env_var": tunnel_port_env_var,
            "url_file_path": url_file_path,
        },
    ).env({tunnel_port_env_var: str(tunnel_port)})

    return image
