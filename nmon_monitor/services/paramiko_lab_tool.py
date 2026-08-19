"""Strict Paramiko transport for the single authorized ServerSense lab host."""
from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any, Dict, Iterable

import paramiko


LAB_HOST = "192.168.36.129"
LAB_USER = "thiru"
LAB_TARGET = f"{LAB_USER}@{LAB_HOST}"
LAB_PRIVATE_KEY = Path.home() / ".ssh" / "serversense_lab"
LAB_KNOWN_HOSTS = Path.home() / ".ssh" / "known_hosts"


class ParamikoLabError(RuntimeError):
    pass


class ParamikoLabTool:
    """Execute fixed Python tools on serversense_lab with strict host verification."""

    def __init__(self, client_factory=paramiko.SSHClient):
        self.client_factory = client_factory

    def _connect(self):
        if not LAB_PRIVATE_KEY.is_file():
            raise ParamikoLabError(f"Dedicated SSH key not found at {LAB_PRIVATE_KEY}")
        if not LAB_KNOWN_HOSTS.is_file():
            raise ParamikoLabError(f"SSH known_hosts not found at {LAB_KNOWN_HOSTS}")

        client = self.client_factory()
        try:
            client.load_host_keys(str(LAB_KNOWN_HOSTS))
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
            private_key = paramiko.Ed25519Key.from_private_key_file(str(LAB_PRIVATE_KEY))
            client.connect(
                hostname=LAB_HOST,
                username=LAB_USER,
                pkey=private_key,
                look_for_keys=False,
                allow_agent=False,
                timeout=10,
                banner_timeout=10,
                auth_timeout=10,
            )
            return client
        except Exception as error:
            client.close()
            raise ParamikoLabError(f"Unable to connect to {LAB_TARGET}: {error}") from error

    def execute_python(
        self,
        script: str,
        arguments: Iterable[str] = (),
        timeout: int = 45,
    ) -> str:
        if not script or not script.strip():
            raise ValueError("Remote Python script is required")
        safe_arguments = [shlex.quote(str(argument)) for argument in arguments]
        command = " ".join(["python3", "-", *safe_arguments])
        client = self._connect()
        try:
            stdin, stdout, stderr = client.exec_command(
                command,
                timeout=timeout,
                get_pty=False,
            )
            stdin.write(script)
            stdin.flush()
            stdin.channel.shutdown_write()
            output = stdout.read().decode("utf-8", errors="replace")
            error_output = stderr.read().decode("utf-8", errors="replace")
            exit_status = stdout.channel.recv_exit_status()
        except Exception as error:
            raise ParamikoLabError(f"Remote Python tool failed: {error}") from error
        finally:
            client.close()
        if exit_status != 0:
            detail = error_output.strip().splitlines()[-1] if error_output.strip() else "unknown error"
            raise ParamikoLabError(
                f"Remote Python tool exited with status {exit_status}: {detail}"
            )
        return output

    def execute_json_python(
        self,
        script: str,
        arguments: Iterable[str] = (),
        timeout: int = 45,
    ) -> Dict[str, Any]:
        output = self.execute_python(script, arguments=arguments, timeout=timeout)
        try:
            payload = json.loads(output)
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise ParamikoLabError("Remote Python tool returned invalid JSON") from error
        if not isinstance(payload, dict):
            raise ParamikoLabError("Remote Python tool must return a JSON object")
        return payload