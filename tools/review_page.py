"""Line-split review page: who sings each lyric line, as buttons Rob can click while the song plays.

    python -m tools.review_page data/songs/rockin-around.json [more songs...]
    python -m tools.review_page --all            # every song (not skits), plus previews/review/index.html

Writes previews/review/<song>.html (gitignored: it shows the lyrics, which stay out of git). Open it in a
browser straight from disk; the audio plays from the show folder. Trees are drawn as they stand seen
from the front: tree 6 (Pip) on the left, tree 1 (Holly) on the right.

On each line: toggle trees, tag it (sync early/late, mouth wrong, too choppy ...) and add a note. The page
saves as you go (browser local storage) and "Export" downloads <song>.review.json; hand that file to
`python -m tools.apply_review` to update data/songs/<song>.json and log the feedback in data/feedback/.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
SHOW = Path.home() / "Documents" / "xLights"
OUT = ROOT / "previews" / "review"
NAMES = {1: "Holly", 2: "Ivy", 3: "Noel", 4: "Jingle", 5: "Bramble", 6: "Pip"}
COLOURS = {1: "#FF2020", 2: "#20D060", 3: "#FFC000", 4: "#FF7A00", 5: "#3050C0", 6: "#FF40C0"}
TAGS = ["split wrong", "too choppy", "should be all", "should be solo", "sync early", "sync late",
        "mouth wrong", "missing words", "is backing", "is lead", "great"]


def song_data(path: Path) -> dict:
    arr = json.loads(path.read_text(encoding="utf-8"))
    timing = json.loads((SHOW / arr["lyrics_timing"]).read_text(encoding="utf-8"))["segments"]
    beats = []
    if arr.get("beats") and (SHOW / arr["beats"]).exists():
        b = json.loads((SHOW / arr["beats"]).read_text(encoding="utf-8"))
        beats = b if isinstance(b, list) else b.get("beats", [])
    from tools.arrange_song import backing_lines
    backing = backing_lines(arr)
    lines = []
    for i, seg in enumerate(timing, 1):
        group = arr["lines"].get(str(i))
        trees = sorted(arr["groups"][group]) if group else []
        lines.append({"n": i, "text": seg["text"], "start": seg["start_time"], "end": seg["end_time"],
                      "words": [[w["text"], w["start_time"], w["end_time"]] for w in seg.get("words", [])],
                      "group": group, "trees": trees, "backing": i in backing})
    secs, prev = [], 0.0
    for s in arr.get("sections", []):
        secs.append({"name": s["name"], "start": prev, "end": s["until"], "look": s.get("look", "")})
        prev = s["until"]
    return {"song": path.stem, "file": str(path.relative_to(ROOT)).replace("\\", "/"),
            "sequence": arr["sequence"], "audio": "file:///" + quote(str(SHOW / arr["audio"]).replace("\\", "/")),
            "lines": lines, "sections": secs, "beats": beats[:2000], "asleep": arr.get("asleep")}


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Review: __TITLE__</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#10141a;--panel:#1a2029;--line:#2a323d;--ink:#e8edf3;--dim:#8b96a5;--acc:#5fb3ff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.4 system-ui,Segoe UI,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--panel);border-bottom:1px solid var(--line);padding:10px 16px}
h1{font-size:17px;margin:0 0 6px}h1 small{color:var(--dim);font-weight:400}
.bar{display:flex;gap:10px;align-items:center;flex-wrap:wrap}audio{width:min(520px,100%);height:36px}
button{background:#263040;color:var(--ink);border:1px solid #384456;border-radius:6px;padding:5px 10px;cursor:pointer;font:inherit}
button:hover{border-color:var(--acc)}.rate{color:var(--dim);font-size:13px}
.stage{display:flex;gap:14px;justify-content:center;padding:8px 0 2px}
.tree{width:44px;text-align:center;font-size:11px;color:var(--dim)}
.tree i{display:block;width:0;height:0;margin:0 auto 3px;border-left:20px solid transparent;border-right:20px solid transparent;border-bottom:44px solid #2a3340;transition:border-color .08s}
.tree.on i{border-bottom-color:var(--c)}.tree.on{color:var(--ink)}
.word{font-size:20px;text-align:center;min-height:30px;color:#fff}
main{max-width:1100px;margin:0 auto;padding:8px 16px 80px}
.sec{margin:18px 0 4px;color:var(--acc);font-weight:600;font-size:13px;text-transform:uppercase;letter-spacing:.05em}
.sec span{color:var(--dim);font-weight:400;text-transform:none;letter-spacing:0}
.row{display:grid;grid-template-columns:48px 1fr auto;gap:10px;align-items:start;padding:7px 8px;border-radius:8px;border:1px solid transparent}
.row.now{background:#1e2a38;border-color:#2f4a66}.row.changed{box-shadow:inset 3px 0 0 #ffb000}
.t{color:var(--dim);font-variant-numeric:tabular-nums;cursor:pointer;font-size:13px;padding-top:3px}
.txt{cursor:pointer}.txt .n{color:var(--dim);font-size:12px;margin-right:6px}.txt .w.on{color:#ffd76a}.row.bk .txt{padding-left:22px;font-style:italic;color:#b9c6d6}.bk-badge{font-size:11px;color:#9fd3ff;border:1px solid #3c6a8f;border-radius:8px;padding:0 6px;margin-left:6px;font-style:normal}
.meta{color:var(--dim);font-size:12px}
.ctl{display:flex;flex-direction:column;gap:5px;align-items:flex-end}
.trees{display:flex;gap:3px}.tb{width:30px;height:28px;padding:0;font-size:12px;opacity:.45}
.tb.on{opacity:1;background:var(--c);color:#000;font-weight:700;border-color:var(--c)}
.quick{display:flex;gap:3px}.quick button{padding:2px 6px;font-size:11px}
.tags{display:flex;gap:3px;flex-wrap:wrap;justify-content:flex-end;max-width:330px}
.tag{padding:1px 6px;font-size:11px;border-radius:10px;opacity:.6}.tag.on{opacity:1;background:#5a3b8c;border-color:#8b63d1}
input.note{width:330px;background:#11161d;border:1px solid var(--line);color:var(--ink);border-radius:6px;padding:4px 7px;font:inherit;font-size:13px}
textarea{width:100%;min-height:70px;background:#11161d;border:1px solid var(--line);color:var(--ink);border-radius:8px;padding:8px;font:inherit}
.help{color:var(--dim);font-size:13px;margin:6px 0 0}
</style></head><body>
<header>
 <h1>__TITLE__ <small>line splits review</small></h1>
 <div class="bar">
  <audio id="au" controls preload="auto" src="__AUDIO__"></audio>
  <span class="rate">speed <button data-r="0.5">½</button><button data-r="0.75">¾</button><button data-r="1">1×</button></span>
  <button id="follow">Follow: on</button>
  <button id="exp">Export review</button>
  <button id="reset" title="Throw away your edits on this page">Reset</button>
  <span id="count" class="rate"></span>
 </div>
 <div class="stage" id="stage"></div>
 <div class="word" id="word"></div>
</header>
<main>
 <p class="help">Trees in standing order as you face them (6 Pip on the left … 1 Holly on the right). Click a time or a line to play from there; <b>space</b> play/pause, <b>←/→</b> 3 s. Toggle trees to change who sings, tag anything that looks wrong, add a note in your own words. Backing lines are indented and italic (sung by the trees not on the lead, on their own track); tag "is backing" / "is lead" where that's wrong. Edits save in this browser; Export when done and give the file to Claude.</p>
 <div id="list"></div>
 <div class="sec">Whole song</div>
 <textarea id="general" placeholder="Anything about the song as a whole: overall balance, who should lead, mouth shapes, timing…"></textarea>
</main>
<script>
const D=__DATA__, NAMES=__NAMES__, COL=__COLOURS__, TAGS=__TAGS__;
const ORDER=[6,5,4,3,2,1];
const KEY="stc-review-"+D.song;
let st=JSON.parse(localStorage.getItem(KEY)||"null")||{lines:{},general:""};
const au=document.getElementById("au");let follow=true;
const orig=n=>D.lines[n-1].trees;
const cur=n=>(st.lines[n]&&st.lines[n].trees)||orig(n);
const L=n=>(st.lines[n]=st.lines[n]||{trees:[...orig(n)],tags:[],note:""});
function save(){localStorage.setItem(KEY,JSON.stringify(st));count();}
function fmt(s){const m=Math.floor(s/60);return m+":"+(s%60).toFixed(1).padStart(4,"0")}
function same(a,b){return a.length==b.length&&a.every((x,i)=>x==b[i])}
// stage
const stage=document.getElementById("stage");
ORDER.forEach(t=>{const d=document.createElement("div");d.className="tree";d.id="tr"+t;d.style.setProperty("--c",COL[t]);d.innerHTML="<i></i>"+t+" "+NAMES[t];stage.appendChild(d)});
// list
const list=document.getElementById("list");let si=0;
D.lines.forEach(ln=>{
 while(si<D.sections.length&&D.sections[si].end<=ln.start){si++}
 if(si<D.sections.length&&!list.querySelector('[data-sec="'+si+'"]')){const s=D.sections[si];const h=document.createElement("div");h.className="sec";h.dataset.sec=si;h.innerHTML=s.name+' <span>'+fmt(s.start)+' · '+s.look+'</span>';list.appendChild(h)}
 const r=document.createElement("div");r.className="row"+(ln.backing?" bk":"");r.id="ln"+ln.n;
 const words=ln.words.length?ln.words.map((w,i)=>'<span class="w" data-i="'+i+'">'+esc(w[0])+'</span>').join(" "):esc(ln.text);
 r.innerHTML='<div class="t">'+fmt(ln.start)+'</div><div class="txt"><span class="n">'+ln.n+'</span>'+words+'<div class="meta">'+(ln.end-ln.start).toFixed(1)+' s · was: '+(ln.group||"nobody")+(ln.backing?'<span class="bk-badge">backing</span>':'')+'</div></div><div class="ctl"><div class="trees"></div><div class="quick"><button data-q="all">all</button><button data-q="none">none</button><button data-q="same">= prev</button></div><div class="tags"></div><input class="note" placeholder="note"></div>';
 const tb=r.querySelector(".trees");
 ORDER.forEach(t=>{const b=document.createElement("button");b.className="tb";b.textContent=t;b.title=NAMES[t];b.style.setProperty("--c",COL[t]);b.onclick=()=>{const l=L(ln.n);l.trees=l.trees.includes(t)?l.trees.filter(x=>x!=t):[...l.trees,t].sort();paint(ln.n);save()};tb.appendChild(b)});
 r.querySelectorAll(".quick button").forEach(b=>b.onclick=()=>{const l=L(ln.n);const q=b.dataset.q;l.trees=q=="all"?[1,2,3,4,5,6]:q=="none"?[]:[...cur(ln.n-1>0?ln.n-1:1)];paint(ln.n);save()});
 const tg=r.querySelector(".tags");
 TAGS.forEach(x=>{const b=document.createElement("button");b.className="tag";b.textContent=x;b.onclick=()=>{const l=L(ln.n);l.tags=l.tags.includes(x)?l.tags.filter(y=>y!=x):[...l.tags,x];paint(ln.n);save()};tg.appendChild(b)});
 const nt=r.querySelector(".note");nt.oninput=()=>{L(ln.n).note=nt.value;save()};
 r.querySelector(".t").onclick=r.querySelector(".txt").onclick=e=>{if(e.target.closest(".ctl"))return;au.currentTime=Math.max(0,ln.start-1);au.play()};
 list.appendChild(r);paint(ln.n);
});
function esc(s){return s.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
function paint(n){const r=document.getElementById("ln"+n),l=st.lines[n]||{trees:orig(n),tags:[],note:""};
 r.querySelectorAll(".tb").forEach(b=>b.classList.toggle("on",l.trees.includes(+b.textContent)));
 r.querySelectorAll(".tag").forEach(b=>b.classList.toggle("on",l.tags.includes(b.textContent)));
 r.querySelector(".note").value=l.note||"";
 r.classList.toggle("changed",!same(l.trees,orig(n))||l.tags.length>0||!!l.note);}
function count(){const n=Object.keys(st.lines).filter(k=>{const l=st.lines[k];return !same(l.trees,orig(+k))||l.tags.length||l.note}).length;document.getElementById("count").textContent=n?n+" line(s) with feedback":""}
const gen=document.getElementById("general");gen.value=st.general||"";gen.oninput=()=>{st.general=gen.value;save()};
// playback follow
let lastNow=0;
function tick(){const t=au.currentTime;let now=0,word="";
 for(const ln of D.lines){if(t>=ln.start-0.15&&t<=ln.end+0.15){now=ln.n;for(let i=0;i<ln.words.length;i++){const w=ln.words[i];if(t>=w[1]&&t<w[2])word=w[0]}break}}
 if(now!=lastNow){if(lastNow)document.getElementById("ln"+lastNow).classList.remove("now");
  if(now){const r=document.getElementById("ln"+now);r.classList.add("now");if(follow&&!au.paused)r.scrollIntoView({block:"center",behavior:"smooth"})}lastNow=now}
 const sing=now?cur(now):[];ORDER.forEach(x=>document.getElementById("tr"+x).classList.toggle("on",sing.includes(x)));
 document.querySelectorAll(".w.on").forEach(e=>e.classList.remove("on"));
 if(now){const ln=D.lines[now-1];ln.words.forEach((w,i)=>{if(t>=w[1]&&t<w[2])document.querySelector("#ln"+now+' .w[data-i="'+i+'"]').classList.add("on")})}
 document.getElementById("word").textContent=word;requestAnimationFrame(tick)}
requestAnimationFrame(tick);
document.querySelectorAll("[data-r]").forEach(b=>b.onclick=()=>au.playbackRate=+b.dataset.r);
document.getElementById("follow").onclick=e=>{follow=!follow;e.target.textContent="Follow: "+(follow?"on":"off")};
document.addEventListener("keydown",e=>{if(e.target.tagName=="INPUT"||e.target.tagName=="TEXTAREA")return;
 if(e.code=="Space"){e.preventDefault();au.paused?au.play():au.pause()}
 if(e.code=="ArrowLeft")au.currentTime-=3;if(e.code=="ArrowRight")au.currentTime+=3});
document.getElementById("reset").onclick=()=>{if(confirm("Throw away all edits on this song?")){st={lines:{},general:""};save();D.lines.forEach(l=>paint(l.n));gen.value=""}};
document.getElementById("exp").onclick=()=>{
 const out={song:D.song,file:D.file,sequence:D.sequence,exported:new Date().toISOString(),general:st.general||"",lines:{}};
 for(const k in st.lines){const l=st.lines[k];if(!same(l.trees,orig(+k))||l.tags.length||l.note)out.lines[k]={was:orig(+k),trees:l.trees,tags:l.tags,note:l.note||""}}
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,1)],{type:"application/json"}));a.download=D.song+".review.json";a.click()};
count();
</script></body></html>"""


def write_page(path: Path) -> Path:
    d = song_data(path)
    page = (PAGE.replace("__TITLE__", html.escape(d["sequence"])).replace("__AUDIO__", html.escape(d["audio"]))
            .replace("__DATA__", json.dumps(d).replace("</", "<\\/")).replace("__NAMES__", json.dumps(NAMES))
            .replace("__COLOURS__", json.dumps(COLOURS)).replace("__TAGS__", json.dumps(TAGS)))
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{path.stem}.html"
    out.write_text(page, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("songs", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true", help="every data/songs/*.json that isn't a skit")
    a = ap.parse_args(argv)
    songs = a.songs or []
    if a.all:
        songs = sorted(p for p in (ROOT / "data" / "songs").glob("*.json") if not p.stem.startswith("skit-"))
    if not songs:
        ap.error("give song files or --all")
    made = []
    for s in songs:
        try:
            made.append((s, write_page(s.resolve())))
            print("wrote", made[-1][1])
        except (OSError, KeyError) as e:
            print(f"skipped {s}: {e}", file=sys.stderr)
    if a.all:
        items = "".join(f'<li><a href="{quote(p.name)}">{html.escape(json.loads(s.read_text(encoding="utf-8"))["sequence"])}</a></li>'
                        for s, p in made)
        (OUT / "index.html").write_text(
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Song reviews</title><style>body{background:#10141a;"
            "color:#e8edf3;font:16px system-ui;padding:24px}a{color:#5fb3ff}li{margin:6px 0}</style></head><body>"
            f"<h1>Line splits review</h1><ul>{items}</ul></body></html>", encoding="utf-8")
        print("wrote", OUT / "index.html")


if __name__ == "__main__":
    main()
