"""Speak into Deepgram Flux directly and time its end-of-turn. No LiveKit, no agent, no model.

Opens a page at http://localhost:8765 with a button. The browser captures the microphone at 48 kHz (what the voice
agent sends), marks the last 10 ms frame that has voice in it (energy above the room's noise), and streams the audio
through this small relay to Flux with the same settings as agents/realtime_base.py (flux-general-en, linear16, 48 kHz,
eot_timeout_ms 5000, the threshold you pick). When Flux says EndOfTurn, the page shows how long after your last voiced
frame that was, plus the transcript. Results are appended to evals/voice/results/flux_mic_test.jsonl.

  cd python && uv run python scripts/flux_mic_test.py
Uses only Deepgram (DEEPGRAM_API_KEY from python/.env).
"""
import asyncio
import json
import os
import ssl
import time
from pathlib import Path
from urllib.parse import urlencode

import certifi
import uvicorn
import websockets
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
KEY = (os.environ.get("DEEPGRAM_API_KEY") or "").strip()
OUT = ROOT / "evals" / "voice" / "results" / "flux_mic_test.jsonl"
OUT.parent.mkdir(parents=True, exist_ok=True)
app = FastAPI()

PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>Flux end-of-turn test</title>
<style>body{font:16px/1.5 -apple-system,Helvetica,Arial,sans-serif;max-width:900px;margin:30px auto;padding:0 16px}
button{font-size:18px;padding:10px 22px;border-radius:8px;border:1px solid #888;cursor:pointer}#go.on{background:#c33;color:#fff}
table{border-collapse:collapse;width:100%;margin-top:16px;font-size:14px}td,th{border:1px solid #ddd;padding:5px 8px;text-align:left}
td.n{text-align:right;white-space:nowrap}#live{color:#555;min-height:1.5em}#meter{height:10px;background:#3b7;width:0}.mbox{width:300px;border:1px solid #ccc;margin:8px 0}</style></head><body>
<h2>Deepgram Flux: how long after your last word does it decide you have finished?</h2>
<p>Pick a threshold, press Start, then speak sentences with a natural pause between them. Each row is one turn.
"After last word" is from the last 10 ms of your audio that had voice in it to Flux's EndOfTurn arriving here.</p>
<label>End-of-turn threshold <select id="thr"><option>0.7</option><option selected>0.85</option><option>0.6</option><option>0.9</option></select></label>
&nbsp;<label>Eager end-of-turn <select id="eager"><option value="">off (as the app)</option><option>0.5</option><option>0.4</option></select></label>
&nbsp;<button id="go">Start</button>
<div class="mbox"><div id="meter"></div></div><div id="live"></div>
<table><thead><tr><th>#</th><th>Thr</th><th>Transcript</th><th class="n">Speech</th><th class="n">Eager after last word</th><th class="n">EndOfTurn after last word</th></tr></thead><tbody id="rows"></tbody></table>
<p id="sum"></p>
<script>
let ws=null, ctx=null, node=null, src=null, stream=null, on=false;
let lastVoiced=0, firstVoiced=0, noise=0.004, eagerAt=null, n=0, results=[];
const live=document.getElementById('live'), meter=document.getElementById('meter');
const worklet=`class P extends AudioWorkletProcessor{constructor(){super();this.b=[]}process(i){const c=i[0][0];if(c){this.b.push(...c);while(this.b.length>=480){this.port.postMessage(new Float32Array(this.b.splice(0,480)))}}return true}}registerProcessor('p',P)`;
function summary(){const thr=[...new Set(results.map(r=>r.thr))];document.getElementById('sum').innerHTML=thr.map(t=>{const v=results.filter(r=>r.thr==t).map(r=>r.eot).sort((a,b)=>a-b);if(!v.length)return'';return `threshold ${t}: ${v.length} turns, median ${v[Math.floor(v.length/2)]} ms, min ${v[0]} ms, max ${v[v.length-1]} ms`}).join('<br>')}
async function start(){
  const thr=document.getElementById('thr').value, eager=document.getElementById('eager').value;
  ws=new WebSocket(`ws://${location.host}/ws?thr=${thr}&eager=${eager}`); ws.binaryType='arraybuffer';
  ws.onmessage=e=>{const m=JSON.parse(e.data); const now=performance.now();
    if(m.type==='status'){live.textContent=m.text;return}
    if(m.type!=='TurnInfo')return;
    if(m.event==='EagerEndOfTurn'&&lastVoiced){eagerAt=Math.round(now-lastVoiced)}
    if(m.event==='TurnResumed'){eagerAt=null}
    if(m.event==='Update'||m.event==='StartOfTurn'){live.textContent='hearing: '+(m.transcript||'')}
    if(m.event==='EndOfTurn'){const eot=Math.round(now-lastVoiced), speech=firstVoiced?((lastVoiced-firstVoiced)/1000).toFixed(1):'?';n++;
      const r={n,thr,eager,transcript:m.transcript,eot,eager_ms:eagerAt,speech_s:speech,confidence:m.end_of_turn_confidence};results.push(r);
      document.getElementById('rows').insertAdjacentHTML('afterbegin',`<tr><td>${n}</td><td>${thr}</td><td>${m.transcript||''}</td><td class=n>${speech} s</td><td class=n>${eagerAt??'-'}</td><td class=n><b>${eot} ms</b></td></tr>`);
      ws.send(JSON.stringify({type:'result',...r})); firstVoiced=0; eagerAt=null; live.textContent=''; summary()}};
  await new Promise(r=>ws.onopen=r);
  stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:false,noiseSuppression:false,autoGainControl:false,channelCount:1}});
  ctx=new AudioContext({sampleRate:48000}); await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([worklet],{type:'text/javascript'})));
  src=ctx.createMediaStreamSource(stream); node=new AudioWorkletNode(ctx,'p'); src.connect(node);
  let frames=0;
  node.port.onmessage=e=>{const f=e.data; let s=0; for(const x of f)s+=x*x; const rms=Math.sqrt(s/f.length); frames++;
    if(frames<50){noise=Math.max(noise,rms)}            // first 0.5 s: learn the room's noise
    const voiced=rms>Math.max(0.012,noise*3); meter.style.width=Math.min(100,rms*800)+'%';
    if(voiced){lastVoiced=performance.now(); if(!firstVoiced)firstVoiced=lastVoiced}
    const pcm=new Int16Array(f.length); for(let i=0;i<f.length;i++){pcm[i]=Math.max(-1,Math.min(1,f[i]))*32767}
    if(ws.readyState===1)ws.send(pcm.buffer)};
  on=true; go.textContent='Stop'; go.classList.add('on'); live.textContent='listening (stay quiet for half a second first)';
}
function stop(){on=false; try{ws.close()}catch(e){} try{ctx.close()}catch(e){} if(stream)stream.getTracks().forEach(t=>t.stop()); go.textContent='Start'; go.classList.remove('on'); live.textContent=''}
const go=document.getElementById('go'); go.onclick=()=>on?stop():start().catch(e=>{live.textContent='error: '+e; stop()});
</script></body></html>"""


@app.get("/")
async def page():
    return HTMLResponse(PAGE)


@app.websocket("/ws")
async def relay(ws: WebSocket):
    await ws.accept()
    thr = ws.query_params.get("thr", "0.85")
    eager = ws.query_params.get("eager", "")
    params = {"model": "flux-general-en", "encoding": "linear16", "sample_rate": "48000",
              "eot_threshold": thr, "eot_timeout_ms": "5000"}
    if eager:
        params["eager_eot_threshold"] = eager
    url = "wss://api.deepgram.com/v2/listen?" + urlencode(params)
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())
    t0 = time.perf_counter()
    try:
        async with websockets.connect(url, additional_headers={"Authorization": f"Token {KEY}"}, ssl=ssl_ctx) as dg:
            await ws.send_text(json.dumps({"type": "status", "text": f"connected to Flux in {int((time.perf_counter() - t0) * 1000)} ms (threshold {thr}); stay quiet for half a second, then speak"}))

            async def from_browser():
                while True:
                    msg = await ws.receive()
                    if msg.get("bytes"):
                        await dg.send(msg["bytes"])
                    elif msg.get("text"):
                        r = json.loads(msg["text"])
                        if r.get("type") == "result":
                            r["at"] = time.time()
                            with open(OUT, "a") as f:
                                f.write(json.dumps(r) + "\n")
                    elif msg.get("type") == "websocket.disconnect":
                        return

            async def from_flux():
                async for m in dg:
                    if isinstance(m, str):
                        await ws.send_text(m)

            done, pending = await asyncio.wait([asyncio.create_task(from_browser()), asyncio.create_task(from_flux())],
                                               return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_text(json.dumps({"type": "status", "text": f"Flux connection failed: {e}"}))
        except Exception:
            pass


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8765")), log_level="warning")
