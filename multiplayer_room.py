"""Authoritative two-player room. Gateway links use loopback TCP and UDP."""
import asyncio
import json
import logging
import math
import secrets
import time
from dataclasses import dataclass, field

from space_duel import Duel, STEP

HOST = "127.0.0.1"
IDLE = (0, 0, False, False)
log = logging.getLogger("duel")


def encode(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode()


@dataclass
class Pilot:
    sid: str
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    deadline: float = 0
    seq: int = -1
    controls: tuple = IDLE
    updated: float = 0
    shot_id: int = -1
    fire: bool = False
    ready: bool = False


class Room(asyncio.DatagramProtocol):
    def __init__(self):
        self.peers = {}
        self.slots = [None, None]
        self.queue = []
        self.offer = None
        self.phase = "lobby"
        self.epoch = self.round = self.serial = 0
        self.game = Duel()
        self.deadline = 0
        self.wins = [0, 0]
        self.result = ""
        self.gateway = None
        self.received = self.stale = self.sent = 0

    def tell(self, sid, **message):
        writer = self.peers.get(sid)
        if writer and not writer.is_closing():
            writer.write(encode(message)+b"\n")

    def seat(self, sid):
        return next((i for i,p in enumerate(self.slots) if p and p.sid==sid), None)

    def snapshot(self):
        w = self.game
        self.serial += 1
        return dict(type="state", serial=self.serial, epoch=self.epoch, phase=self.phase,
                    tick=w.tick, round=self.round, wins=self.wins, result=self.result,
                    occupied=[bool(p) for p in self.slots], remaining=max(0,math.ceil(self.deadline-time.monotonic())),
                    ships=[[round(s.x,2),round(s.y,2),round(s.angle,4),s.hp,s.boost,s.flash,s.thrust] for s in w.ships],
                    rocks=[[round(r.x,2),round(r.y,2)] for r in w.rocks],
                    traces=[[t.x,t.y,t.end_x,t.end_y,t.owner] for t in w.traces],
                    ack=[p.seq if p else -1 for p in self.slots])

    def transition(self, phase, seconds=0):
        self.phase = phase
        self.epoch += 1
        self.deadline = time.monotonic()+seconds
        for p in filter(None,self.slots):
            p.controls, p.fire, p.seq, p.shot_id = IDLE, False, -1, -1
        log.info("phase=%s round=%d tick=%d",phase,self.round,self.game.tick)
        state = self.snapshot()
        for sid in self.peers:
            self.tell(sid, **state)

    def start(self):
        self.round += 1
        self.result = ""
        self.game = Duel(self.round)
        for p in self.slots:
            p.ready = False
        self.transition("countdown",3)

    def assign(self, sid):
        i = self.slots.index(None)
        self.slots[i] = p = Pilot(sid)
        self.tell(sid,type="seat",seat=i,token=p.token)
        if all(p and p.sid for p in self.slots):
            self.start()
        else:
            self.transition("lobby")

    def promote(self):
        now = time.monotonic()
        if self.offer and now>=self.offer[1]:
            self.tell(self.offer[0],type="visitor")
            self.offer = None
        if self.queue and not self.offer and None in self.slots:
            sid = self.queue.pop(0)
            self.offer = (sid,now+10)
            self.tell(sid,type="offer")
        for n,sid in enumerate(self.queue,1):
            self.tell(sid,type="queue",position=n)

    def depart(self, sid, leave=False):
        if sid in self.queue:
            self.queue.remove(sid)
        if self.offer and self.offer[0]==sid:
            self.offer = None
        i = self.seat(sid)
        if i is not None:
            p = self.slots[i]
            if not leave:
                p.sid = ""
                p.deadline = time.monotonic()+60
                if self.phase in ("play","countdown","paused"):
                    self.transition("paused",60)
                    self.deadline = min(q.deadline for q in self.slots if q and not q.sid)
            else:
                self.vacate(i)
        self.promote()

    def vacate(self, i):
        other = self.slots[1-i]
        if self.phase in ("play","paused","countdown"):
            if other and other.sid:
                self.wins[1-i] += 1
                self.result = ("Blue","Amber")[1-i]+" wins by forfeit"
            else:
                self.result = "Match cancelled"
        self.slots[i] = None
        self.transition("over" if other and self.result else "lobby")
        if not other:
            self.wins = [0,0]
            self.result = ""
        self.promote()

    def command(self, sid, m):
        kind = m.get("type")
        i = self.seat(sid)
        if kind=="leave":
            self.depart(sid,True)
            self.tell(sid,type="visitor")
        elif kind=="resume" and i is None:
            token = m.get("token")
            for j,p in enumerate(self.slots):
                if p and isinstance(token,str) and token.isascii() and secrets.compare_digest(p.token,token):
                    if p.sid:
                        self.tell(sid,type="seat_busy")
                        return
                    if time.monotonic()>=p.deadline:
                        break
                    p.sid, p.seq = sid,-1
                    self.tell(sid,type="seat",seat=j,token=p.token)
                    if all(q and q.sid for q in self.slots):
                        if self.phase=="paused":
                            self.transition("countdown",3)
                        elif self.phase=="lobby":
                            self.start()
                    self.tell(sid,**self.snapshot())
                    return
            self.tell(sid,type="visitor",expired=True)
        elif kind=="join" and i is None and sid not in self.queue:
            if self.offer and self.offer[0]==sid:
                if time.monotonic()<self.offer[1]:
                    self.offer = None
                    self.assign(sid)
                self.promote()
            elif None in self.slots and not self.offer:
                self.assign(sid)
            else:
                self.queue.append(sid)
                self.promote()
        elif i is not None:
            p = self.slots[i]
            if kind=="rematch" and self.phase=="over" and all(self.slots):
                p.ready = True
                self.tell(sid,type="ready")
                if all(q.sid and q.ready for q in self.slots):
                    self.start()

    async def connection(self, reader, writer):
        sid = secrets.token_hex(16)
        self.peers[sid] = writer
        self.tell(sid,type="channel",channel=sid)
        self.tell(sid,**self.snapshot())
        try:
            while line := await reader.readline():
                self.command(sid,json.loads(line))
                await writer.drain()
        except (OSError,ValueError):
            pass
        finally:
            self.peers.pop(sid,None)
            self.depart(sid)
            writer.close()

    def connection_made(self, transport):
        self.udp = transport

    def datagram_received(self, data, addr):
        if addr!=self.gateway or self.phase!="play":
            return
        try:
            packet = json.loads(data)
            sid, epoch = packet[:2]
            i = self.seat(sid)
            if i is None or epoch!=self.epoch:
                return
            p = self.slots[i]
            if len(packet)==3:
                shot = packet[2]
                if type(shot) is int and 0<shot<=2**53-1:
                    if shot>p.shot_id:
                        p.shot_id, p.fire = shot, True
                    self.tell(sid,type="shot_ack",epoch=epoch,shot=shot)
                return
            seq, turn, thrust, boost = packet[2:]
            if type(seq) is not int or seq<=p.seq:
                self.stale += 1
                return
            if turn not in (-1,0,1) or thrust not in (-.65,0,.35,1) or type(boost) is not bool:
                return
            p.seq, p.controls, p.updated = seq,(turn,thrust,False,boost),time.monotonic()
            self.received += 1
        except (ValueError,TypeError):
            return

    async def run(self):
        step_number = 0
        due = time.monotonic()
        while True:
            now = time.monotonic()
            for i,p in enumerate(self.slots):
                if p and not p.sid and now>=p.deadline:
                    self.vacate(i)
            if self.offer and now>=self.offer[1]:
                self.promote()
            if self.phase=="countdown" and now>=self.deadline:
                self.transition("play")
            if self.phase=="play":
                controls = []
                for p in self.slots:
                    turn,thrust,_,boost = p.controls if now-p.updated<.4 else IDLE
                    controls.append((turn,thrust,p.fire,boost))
                    p.fire = False
                hull = tuple(s.hp for s in self.game.ships)
                self.game.step(*controls)
                if hull != tuple(s.hp for s in self.game.ships):
                    update = self.snapshot()
                    for sid in self.peers:
                        self.tell(sid,**update)
                if self.game.result:
                    a,b = [s.hp for s in self.game.ships]
                    self.result = "Draw" if a==b else ("Blue" if a>b else "Amber")+" wins"
                    if a!=b:
                        self.wins[int(b>a)] += 1
                    self.transition("over")
            if self.peers and step_number%3==0:
                packet = encode(self.snapshot())
                self.udp.sendto(packet,self.gateway)
                self.sent += 1
            if self.peers and step_number%600==0:
                log.info("tick=%d udp_inputs=%d stale_inputs=%d udp_snapshots=%d",self.game.tick,self.received,self.stale,self.sent)
            step_number += 1
            due = max(due+STEP,now-.1)
            await asyncio.sleep(max(0,due-time.monotonic()))
