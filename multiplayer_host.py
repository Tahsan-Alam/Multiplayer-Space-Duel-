"""Serve the browser game and bridge WebSockets to the local match sockets."""
import argparse
import asyncio
import contextlib
import errno
import json
import logging
import os
import re
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web, WSMsgType
from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
from multiplayer_room import HOST, Room, encode

ROOT = Path(__file__).resolve().parent
FILES = {"/":"multiplayer.html","/multiplayer.js":"multiplayer.js","/style.css":"style.css"}
FILES.update({"/assets/"+name+".png":"assets/"+name+".png"
              for name in ["interceptor","raider"]+[f"rock{i}" for i in range(5)]})
log = logging.getLogger("duel")


class Gateway(asyncio.DatagramProtocol):
    def __init__(self, tcp_port, udp_port, public):
        self.stun = os.environ.get('DUEL_STUN_URL', 'stun:stun.cloudflare.com:3478' if public else '')
        servers = [RTCIceServer(self.stun)] if self.stun else []
        if os.environ.get('DUEL_TURN_URL'):
            servers.append(RTCIceServer(os.environ['DUEL_TURN_URL'],
                                        username=os.getenv('DUEL_TURN_USER'),credential=os.getenv('DUEL_TURN_PASSWORD')))
        self.rtc_config = RTCConfiguration(iceServers=servers)
        self.tcp_port = tcp_port
        self.core = (HOST,udp_port)
        self.listeners = set()

    def connection_made(self, transport):
        self.udp = transport

    def datagram_received(self, data, addr):
        if addr==self.core:
            for queue in self.listeners:
                if queue.empty():
                    queue.put_nowait(data)

    async def websocket(self, request):
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc!=request.host:
            raise web.HTTPForbidden()
        if len(self.listeners)>=32:
            raise web.HTTPServiceUnavailable(text="Room is full. Try again later.")
        ws = web.WebSocketResponse(max_msg_size=32768)
        await ws.prepare(request)
        reader,writer = await asyncio.open_connection(HOST,self.tcp_port)
        channel = json.loads(await reader.readline())["channel"]
        queue = asyncio.Queue(maxsize=1)
        self.listeners.add(queue)

        peer = RTCPeerConnection(self.rtc_config)
        game = peer.createDataChannel("game", ordered=False, maxRetransmits=0)
        rtc_ready = False
        window_start, count = time.monotonic(), 0

        def realtime(m):
            nonlocal window_start, count
            now = time.monotonic()
            if now-window_start>=1:
                window_start,count = now,0
            count += 1
            if count>120 or not isinstance(m,dict):
                return
            if m.get("type")=="fire":
                packet = [channel,m.get("epoch"),m.get("shot")]
            elif m.get("type")=="input":
                packet = [channel,m.get("epoch"),m.get("seq"),m.get("turn"),m.get("thrust"),m.get("boost")]
            else:
                return
            self.udp.sendto(encode(packet),self.core)

        @game.on("message")
        def receive_game(raw):
            nonlocal rtc_ready
            if isinstance(raw,str) and len(raw)<=1024:
                if raw=="ready":
                    rtc_ready = True
                else:
                    with contextlib.suppress(ValueError):
                        realtime(json.loads(raw))

        async def offer():
            await peer.setLocalDescription(await peer.createOffer())
            await ws.send_json(dict(type="offer_sdp",sdp=peer.localDescription.sdp,stun=self.stun))

        async def reliable():
            while line := await reader.readline():
                await ws.send_str(line.decode())

        async def snapshots():
            while True:
                packet = (await queue.get()).decode()
                if rtc_ready and game.readyState=="open":
                    if game.bufferedAmount<16384:
                        game.send(packet)
                else:
                    await ws.send_str(packet)

        async def browser():
            nonlocal rtc_ready
            seen = time.monotonic()
            count = 0
            while True:
                msg = await ws.receive(timeout=5)
                if msg.type!=WSMsgType.TEXT:
                    break
                now = time.monotonic()
                if now-seen>=1:
                    count,seen = 0,now
                count += 1
                if count>120:
                    break
                m = json.loads(msg.data)
                if not isinstance(m,dict):
                    break
                kind = m.get("type")
                if kind=="ping":
                    await ws.send_json(dict(type="pong",at=m.get("at")))
                elif kind=="answer_sdp" and peer.signalingState=="have-local-offer":
                    await peer.setRemoteDescription(RTCSessionDescription(m["sdp"], "answer"))
                elif kind=="fallback":
                    rtc_ready = False
                elif kind in ("input","fire"):
                    realtime(m)
                elif kind in ("join","resume","rematch","leave"):
                    writer.write(encode(m)+b"\n")
                    await writer.drain()

        tasks = [asyncio.create_task(f()) for f in (browser,reliable,snapshots)]
        negotiation = asyncio.create_task(offer())
        try:
            await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.listeners.discard(queue)
            tasks.append(negotiation)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            await peer.close()
            writer.close()
            await ws.close()
        return ws


async def static(request):
    relative = FILES.get(request.path)
    if not relative:
        raise web.HTTPNotFound()
    return web.FileResponse(ROOT/relative,headers={"Cache-Control":"no-cache","X-Content-Type-Options":"nosniff"})


async def serve(port, public):
    room = Room()
    loop = asyncio.get_running_loop()
    tcp = await asyncio.start_server(room.connection,HOST,0,limit=4096)
    udp,_ = await loop.create_datagram_endpoint(lambda:room,local_addr=(HOST,0))
    gateway = Gateway(tcp.sockets[0].getsockname()[1],udp.get_extra_info("sockname")[1],public)
    bridge,_ = await loop.create_datagram_endpoint(lambda:gateway,local_addr=(HOST,0))
    room.gateway = bridge.get_extra_info("sockname")
    app = web.Application()
    app.router.add_get("/ws",gateway.websocket)
    app.router.add_get("/{path:.*}",static)
    runner = web.AppRunner(app,access_log=None)
    await runner.setup()
    tunnel = None
    simulation = asyncio.create_task(room.run())
    try:
        local = f"http://{HOST}:{port}"
        try:
            await web.TCPSite(runner,HOST,port).start()
        except OSError as exc:
            if exc.errno not in (errno.EADDRINUSE, 10048):
                raise
            raise SystemExit(
                f"Port {port} is already in use. Open {local}/ to check for a running game.\n"
                "If Space Duel opens, use the Guest invite from the original host terminal.\n"
                "To restart it, press Ctrl+C in that terminal first."
            ) from None
        print("Host player opens:",local,flush=True)
        print(f"Wireshark loopback filter: tcp.port == {gateway.tcp_port} || udp.port == {gateway.core[1]}",flush=True)
        if public:
            binary = shutil.which("cloudflared") or Path(sys.executable).with_name("cloudflared.exe")
            if not Path(binary).is_file():
                raise SystemExit("Install cloudflared on the host or add it to PATH, then launch again.")
            tunnel = await asyncio.create_subprocess_exec(str(binary),"tunnel","--no-autoupdate","--url",local,
                                                         stderr=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.DEVNULL)
            while line := await tunnel.stderr.readline():
                text = line.decode(errors="replace").strip()
                url = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b",text)
                if url:
                    print("Guest invite:",url.group(),flush=True)
                elif "ERR" in text or "Registered tunnel" in text:
                    print(text,flush=True)
            raise SystemExit(f"Tunnel exited ({await tunnel.wait()}). Restart the host for a fresh invite.")
        await simulation
    finally:
        if tunnel and tunnel.returncode is None:
            tunnel.terminate()
            await tunnel.wait()
        simulation.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await simulation
        await runner.cleanup()
        tcp.close()
        await tcp.wait_closed()
        udp.close()
        bridge.close()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--public",action="store_true",help="Create a temporary HTTPS guest link")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(message)s")
    try:
        asyncio.run(serve(args.port,args.public))
    except KeyboardInterrupt:
        pass
