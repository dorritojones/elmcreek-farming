"""Reads a Farming Simulator 25 dedicated server's stats feed."""
import asyncio
import ipaddress
import socket
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urlsplit

import aiohttp

from .services import Refused

FEED_PATH = "/feed/dedicated-server-stats.xml"
MAX_BYTES = 5_000_000


def check_url(url):
    """Accept only a stats feed link, so the bot can't be aimed at other things."""
    url = url.strip()
    try:
        parts = urlsplit(url)
        parts.port  # raises on a bad port
    except ValueError:
        parts = None
    if (not parts or len(url) > 300 or parts.scheme not in ("http", "https")
            or not parts.hostname or parts.username or parts.password
            or not parts.path.endswith(FEED_PATH) or not parse_qs(parts.query).get("code")):
        raise Refused(f"Use the full stats link from the server's web panel: "
                      f"http(s)://address{FEED_PATH}?code=...")
    return url


async def _check_address(host):
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        raise Refused("I couldn't find that address.") from None
    for *_, address in found:
        ip = ipaddress.ip_address(address[0].split("%")[0])
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise Refused("That address isn't allowed.")


def parse(data):
    """Turn the feed's XML into a dict. A stopped game server has no name."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise Refused("The server sent something that isn't a stats feed.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        root = None
    if root is None or root.tag != "Server":
        raise Refused("The server sent something that isn't a stats feed.")
    slots = root.find("Slots")
    players = []
    for p in slots if slots is not None else []:
        if p.get("isUsed") == "true" and (p.text or "").strip():
            uptime = p.get("uptime", "")
            players.append((p.text.strip(), int(uptime) if uptime.isdigit() else None))
    return {"name": root.get("name", ""), "map": root.get("mapName", ""),
            "version": root.get("version", ""), "players": players,
            "capacity": slots.get("capacity", "?") if slots is not None else "?"}


async def fetch(url):
    """Errors never include the URL, because it holds the access code."""
    await _check_address(urlsplit(url).hostname)
    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, allow_redirects=False) as response:
                if response.status != 200:
                    raise Refused(f"The server answered with status {response.status}.")
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise Refused("The server's reply was too large.")
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        raise Refused("I couldn't reach the game server.") from None
    return parse(bytes(data))
