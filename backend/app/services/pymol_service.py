import asyncio
import socket
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _is_pymol_socket_alive(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def build_pymol_command_sequence(
    receptor_path: str,
    pose_path: Optional[str],
    output_png_path: str,
    output_pse_path: str,
    interacting_residues: list[dict[str, Any]],
    binding_site: Optional[dict[str, Any]] = None,
) -> list[str]:
    commands = [
        f"load {receptor_path.replace(chr(92), '/')}, receptor",
        "hide everything, receptor",
        "show cartoon, receptor",
        "color slate, receptor",
    ]
    if binding_site and binding_site.get("residues"):
        res_nums = "+".join(str(r["resseq"]) for r in binding_site["residues"][:20] if r.get("resseq"))
        if res_nums:
            commands.append(f"select pocket_residues, receptor and resi {res_nums}")
            commands.append("show sticks, pocket_residues")
            commands.append("color paleyellow, pocket_residues")

    if pose_path:
        commands.append(f"load {pose_path.replace(chr(92), '/')}, docked_ligand")
        commands.append("show sticks, docked_ligand")
        commands.append("util.cbac docked_ligand")

    if interacting_residues:
        top_res = "+".join(str(r["resseq"]) for r in interacting_residues[:12] if r.get("resseq"))
        if top_res:
            commands.append(f"select interacting_res, receptor and resi {top_res}")
            commands.append("show sticks, interacting_res")
            commands.append("color orange, interacting_res")
            commands.append("label interacting_res and name CA, resn+resi")

    if pose_path:
        commands.append("zoom docked_ligand, 8")
    elif binding_site and binding_site.get("residues"):
        commands.append("zoom pocket_residues, 8")
    else:
        commands.append("zoom receptor")

    commands.append("ray 1200, 900")
    commands.append(f"png {output_png_path.replace(chr(92), '/')}")
    commands.append(f"save {output_pse_path.replace(chr(92), '/')}")
    return commands


async def render_via_pymol_mcp(
    pymol_mcp_python: str,
    pymol_mcp_script: str,
    commands: list[str],
) -> list[dict[str, str]]:
    """
    Connect to the existing PyMOL MCP server over stdio and invoke its verified
    `parse_and_execute(user_input=...)` tool.
    """
    server_params = StdioServerParameters(
        command=pymol_mcp_python,
        args=[pymol_mcp_script],
    )
    results: list[dict[str, str]] = []
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_resp = await session.list_tools()
            tool_names = [t.name for t in tools_resp.tools]
            if "parse_and_execute" not in tool_names:
                raise RuntimeError(f"Expected 'parse_and_execute' tool in PyMOL MCP, got {tool_names}")
            for cmd_text in commands:
                res = await session.call_tool("parse_and_execute", {"user_input": cmd_text})
                text_out = ""
                if res.content:
                    text_out = " ".join(getattr(c, "text", str(c)) for c in res.content)
                results.append({"command": cmd_text, "output": text_out})
    return results


def render_via_headless_pymol(
    pymol_bin_path: str,
    commands: list[str],
) -> str:
    """
    Deployment-compatible headless PyMOL runner (`pymol.exe -cq script.pml`)
    used when PyMOL GUI socket plugin on localhost:9876 is not running.
    """
    bin_path = Path(pymol_bin_path)
    if not bin_path.exists():
        raise FileNotFoundError(f"PyMOL executable not found at {bin_path}")

    with tempfile.TemporaryDirectory(prefix="predock_pymol_") as tmpdir:
        pml = Path(tmpdir) / "render.pml"
        pml.write_text("\n".join(commands) + "\nquit\n", encoding="utf-8")
        proc = subprocess.run(
            [str(bin_path), "-cq", str(pml)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        if proc.returncode != 0:
            raise RuntimeError(f"Headless PyMOL failed (exit {proc.returncode}): {output}")
        return output.strip()


async def generate_pymol_visualisation(
    pymol_mcp_python: str,
    pymol_mcp_script: str,
    pymol_bin_path: str,
    pymol_socket_host: str,
    pymol_socket_port: int,
    receptor_text: str,
    receptor_ext: str,
    pose_pdb_text: Optional[str],
    interacting_residues: list[dict[str, Any]],
    binding_site: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="predock_vis_") as tmpdir:
        tmp = Path(tmpdir)
        rec_file = tmp / f"receptor.{receptor_ext}"
        rec_file.write_text(receptor_text, encoding="utf-8")

        pose_file: Optional[Path] = None
        if pose_pdb_text:
            pose_file = tmp / "docked_pose.pdb"
            pose_file.write_text(pose_pdb_text, encoding="utf-8")

        png_file = tmp / "complex_view.png"
        pse_file = tmp / "complex_session.pse"
        commands = build_pymol_command_sequence(
            receptor_path=str(rec_file),
            pose_path=str(pose_file) if pose_file else None,
            output_png_path=str(png_file),
            output_pse_path=str(pse_file),
            interacting_residues=interacting_residues,
            binding_site=binding_site,
        )

        mode_used = "pymol_mcp"
        logs: Any = None
        if _is_pymol_socket_alive(pymol_socket_host, pymol_socket_port):
            logs = await render_via_pymol_mcp(pymol_mcp_python, pymol_mcp_script, commands)
        else:
            mode_used = "headless_pymol_fallback"
            logs = await asyncio.to_thread(render_via_headless_pymol, pymol_bin_path, commands)

        png_bytes = png_file.read_bytes() if png_file.exists() else None
        pse_bytes = pse_file.read_bytes() if pse_file.exists() else None
        return {
            "mode": mode_used,
            "commands": commands,
            "logs": logs,
            "png_bytes": png_bytes,
            "pse_bytes": pse_bytes,
        }
