# Space Duel

Space Duel is a two-ship, hitscan arcade game for ECE:3540 Communication Networks. Play solo against the CPU in Python, or host an online duel on your laptop. Both multiplayer pilots use a browser. The laptop decides movement, collisions, damage, time, and score.

## Host an online duel on Windows

### Start the server

Open a terminal in the repository folder. On this laptop the virtual environment and tunnel client are already installed. Choose the commands for your shell. Activate the virtual environment once each time you open a new terminal.

**Git Bash**

```bash
source .venv/Scripts/activate
python multiplayer_host.py --public
```

**PowerShell**

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned -Force
.\.venv\Scripts\Activate.ps1
python multiplayer_host.py --public
```

The first PowerShell line allows the local activation script to run in the current terminal. You can skip it if your terminal already permits activation. On a configured laptop, double-clicking **Host Multiplayer.cmd** also starts the public server.

### Find the guest link

Look in the **same terminal where you started the server**. The host address appears first. Wait for the line beginning with `Guest invite:`. Example output:

```text
Host player opens: http://127.0.0.1:8765
Guest invite: https://<your-session-name>.trycloudflare.com
```

1. **On the laptop**, open the host address and click **Join duel**.
2. **For your opponent**, copy the full HTTPS URL printed after `Guest invite:` and send it to them. They open it in their browser and click **Join duel**. Phones have touch controls.
3. Keep the laptop awake and the terminal open while playing. Press **Ctrl+C** in that terminal to stop hosting. Starting the public server again generates a new guest link. Run `deactivate` if you also want to leave the virtual environment.

For a local test, run `python multiplayer_host.py` after activation and open the host address in two browser sessions. The `--public` flag enables the guest link. The default port is 8765. If the server is already running, use the invite in its existing terminal.

### One-time setup on a fresh Windows checkout

Install Python 3.11 or later with Tk. From the repository folder, use either shell:

**Git Bash**

```bash
py -3 -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements-multiplayer.txt
winget install --id Cloudflare.cloudflared --exact
```

**PowerShell**

```powershell
py -3 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned -Force
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-multiplayer.txt
winget install --id Cloudflare.cloudflared --exact
```

After installing cloudflared, open a new terminal in the repository and follow **Start the server** above. Only the host needs these tools. The tunnel forwards the public URL to the laptop, so the guest needs only a browser and the host can leave router port forwarding disabled. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

### Multiplayer controls and reconnection

Use the solo flight keys listed below, or the touch buttons. Hosts and guests fly under the same rules. **Leave seat** during a live match concedes it. Closing or losing the connection reserves the seat for 60 seconds and freezes the match. Reopen the same game link in the same browser profile within 60 seconds to reclaim the ship, hull and round automatically. The browser keeps the private reconnect token across tab closures. Choosing **Leave seat** releases the seat immediately. A different browser profile, device or invite hostname has separate storage. A waiting third player receives a ten-second offer when a seat opens.

### Network design and course measurements

Each browser opens a WebSocket to the laptop for signaling, seats, reconnection and reliable events. The laptop offers an unordered WebRTC data channel with zero automatic retransmissions. Open **Network stats** on each browser to see its active transport and received RTC snapshot count. Gameplay uses the WebSocket during negotiation or when the RTC path is unavailable, so the public invite still works on restricted networks.

| Traffic | Preferred browser transport | Behavior |
| --- | --- | --- |
| Movement, turn and boost | WebRTC | Inputs are sampled at 30 Hz. The simulation discards old sequence numbers. |
| World snapshots | WebRTC | The laptop simulates at 60 Hz and sends periodic state at 20 Hz. Newer snapshots replace older ones. |
| Hitscan fire request | WebRTC | Each shot has an ID scoped to the seat and phase. The browser briefly retries the same ID until acknowledged. The host deduplicates it and applies the usual firing cooldown. |
| Shot receipt, hull changes, match transitions and results | WebSocket | A receipt confirms the request reached the room. Authoritative hull and round updates tell the players what happened. |

The public tunnel serves the page and signaling. WebRTC negotiates its own connection using ICE. Public mode defaults to Cloudflare STUN. For networks requiring a relay, the host supports environment variables `DUEL_TURN_URL`, `DUEL_TURN_USER`, and `DUEL_TURN_PASSWORD` for your TURN service; the host uses these credentials locally. You can override the STUN endpoint with `DUEL_STUN_URL`. [WebRTC TURN guide](https://webrtc.org/getting-started/turn-server/) | [Cloudflare STUN endpoint](https://developers.cloudflare.com/realtime/turn/)

The gateway still forwards controls, shot requests and periodic snapshots over loopback UDP, and reliable events over loopback TCP. The printed Wireshark filter isolates that internal hop. To demonstrate browser WebRTC, record **Network stats** showing an increasing RTC snapshot count and inspect the selected ICE candidate pair in the browser's WebRTC internals during the match.

To collect evidence from your own run:

1. Start hosting. Copy the exact **Wireshark loopback filter** printed in the console. The internal ports change on each launch.
2. Start Wireshark on the Npcap loopback adapter. Apply the printed expression as a **display filter**. Join both players, maneuver, fire, then reload one tab and resume.
3. Compare the repeated UDP datagrams with reliable TCP commands. Record the server tick before and after the freeze. Open **Network stats** on the guest to see browser round-trip time and the last acknowledged movement sequence. The hosting console logs transitions and cumulative UDP input, stale-input and snapshot counters.
4. Capture lengths, timing, counts, and relevant screenshots for your report. Raw TCP streams can contain private session tokens, so omit token values from shared evidence.

The WAN browser path and the local UDP hop measure different things. The displayed RTT measures browser-to-gateway ping/pong. It is independent of the loopback UDP measurements.

## Run solo

Use Python 3.9 or later with Tk and a desktop display. From the repository directory run:

```sh
python space_duel.py
```

On Windows, double-click **Play Space Duel.cmd** or run `py -3 space_duel.py`. On macOS or Linux, use `python3` if that is your Python command. All game code, graphics, and effects run locally using the standard library. If Tk is missing, enable Tcl/Tk in your Python installation or install your distribution’s Python Tk package.

## Play a duel

Press **1**, **2**, or **3** on the title screen to select Cadet, Ace, or Veteran, then press **Enter**. You can also click a rival and **Launch Duel**. Both ships start with 100 hull points. Aim the nose directly at the rival and press Space. Hitscan fire resolves instantly out to 540 arena units, stopping at the arena wall. The blue nose sight shows your heading, and a brief tracer marks each shot. The first asteroid in the way absorbs the shot. A ship hit costs 10 hull points and an asteroid collision costs 8. Both ships can slide along the walls. Asteroids bounce off them.

Destroy the raider or finish the 90-second round with more hull remaining. Equal hull at timeout is a draw. The scoreboard counts round wins for this session. Press **Enter** after the result for a rematch.

| Input | Action |
| --- | --- |
| A / D or left / right | Rotate |
| W / S or up / down | Thrust / reverse |
| Space | Fire (hold for repeated shots) |
| Shift | Boost forward, with a four-second recharge |
| Esc or P | Pause / resume |

Press **M** to toggle arcade sound effects in solo or multiplayer. Browser players can also use **Sound on/off**; their preference carries over to the next visit. On Linux, the native solo game uses `aplay` when available.

## Source

`space_duel.py` contains the fixed-step simulation (`Duel`), computer pilot, and Tk arcade display (`Arcade`). The earlier browser prototype starts at `index.html`.

## Artwork

Ship and asteroid sprites are adapted from Kenney's CC0 *Space Shooter Redux*. The included PNG sheets contain resized, rotated frames for offline play. [Original art pack](https://opengameart.org/content/space-shooter-redux) | [Included license](assets/KENNEY-LICENSE.txt)
