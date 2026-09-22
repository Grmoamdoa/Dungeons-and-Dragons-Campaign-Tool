"""Build the local, dependency-free design gallery. Run from any directory."""
from pathlib import Path
import html
import json

ROOT = Path(__file__).resolve().parent
concepts = [
    ("01", "Campaign workbench", "01-campaign-workbench.png", "Author the evening", "Assets, cinematic preview, clip properties, and the three-track timeline share one workspace.", "Maps filtering and descriptive metadata are proposals. The existing drag/drop, timing and playback model stays intact."),
    ("02", "Encounter setup", "02-encounter-atelier-v2.png", "Prepare the battlefield", "Persistent stage tabs, complete-map thumbnails, a token tray, and a parchment inspector.", "Keep per-stage grid, tokens, fog and terrain. The music-preview affordance is exploratory."),
    ("03", "Live DM command", "03-live-dm-command-v2.png", "Run the session", "A map-led workspace with explicit token states, manual rule controls, and a proposed player-output preview.", "Docking and the preview are new UI work. Preserve the battle log, skip editor, movement rule and aspect controls beyond this simplified view."),
    ("04", "Token dossier", "04-token-dossier.png", "Know the cast", "An open-folio profile editor, portrait roster, and clear separation of base stats from persistent current HP.", "New Profile and alternate navigation are exploratory. Decorative copy is not final; this is not an inventory or full character-sheet system."),
    ("05", "Initiative & resolution", "05-initiative-and-resolution.png", "Resolve the moment", "Editable initiative is highlighted; action outcome, damage, conditions, and timing read in a clear sequence.", "Preserve life status as well as participation, all conditions, AOE sequencing, and initiative's apply-on-close behavior."),
    ("06", "Menus & controls", "06-menus-and-controls.png", "Unify the details", "A common visual language for menu selection, focus, disabled controls, immediate rule changes, hotkeys and notes.", "Shortcut examples are illustrative and platform-dependent. Scope labels remain informational.")
]
refs = json.loads((ROOT / "references/sources.json").read_text())
e = html.escape
def image_button(src, title, loading="lazy"):
    return f'<button class="image-button" data-image="{e(src)}" data-title="{e(title)}" aria-label="Enlarge {e(title)}"><img src="{e(src)}" alt="{e(title)}" loading="{loading}"></button>'

cards = []
for number, title, file, eyebrow, desc, note in concepts:
    cards.append(f'<article class="concept" id="concept-{number}">{image_button("concepts/"+file,title)}<div class="card-body"><span class="eyebrow">{number} / {e(eyebrow)}</span><h3>{e(title)}</h3><p>{e(desc)}</p><details><summary>Functional notes</summary><p>{e(note)}</p></details><a class="text-link" href="concepts/{file}" download>Download PNG ↗</a></div></article>')
ref_cards = []
for r in refs:
    ref_cards.append(f'<article class="reference">{image_button("references/"+r["file"],r["title"])}<div class="card-body"><h3>{e(r["title"])}</h3><p>{e(r["note"])}</p><a href="{e(r["source"])}" target="_blank" rel="noopener">Source page ↗</a></div></article>')
capture_titles = ["Main window · empty project","File menu","Encounter setup · sample data","DM panel · visible scroll area","Initiative manager · sample data","Profile manager","Token profile editor","Manual controls","Hotkey settings","Action resolution","Token notes","User manual"]
captures = []
for title, path in zip(capture_titles, sorted((ROOT/"current-ui").glob("*.png"))):
    captures.append(f'<article class="capture">{image_button("current-ui/"+path.name,title)}<h3>{e(title)}</h3></article>')
page = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>D&D Campaign Presenter · UI design study</title>
<style>
:root{--bg:#171817;--panel:#23231f;--line:#4b4435;--gold:#d6b879;--text:#eee6d3;--muted:#b8b3a5;--ink:#25231f}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:90px}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.65 system-ui,-apple-system,sans-serif}
a{color:var(--gold);text-underline-offset:4px}button{font:inherit}button:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid var(--gold);outline-offset:5px}
.wrap{width:min(1400px,92%);margin:auto}header{border-bottom:1px solid var(--line);background:#1c1d19;position:sticky;top:0;z-index:5}
header .wrap{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:17px 0}.brand{font-size:13px;text-transform:uppercase;letter-spacing:.14em;color:var(--text)}
nav{display:flex;gap:24px}nav a{font-size:13px;text-decoration:none;color:var(--muted)}nav a:hover{color:var(--gold)}
.hero{padding:62px 0 30px;display:grid;grid-template-columns:1.4fr 1fr;gap:50px;align-items:end}.eyebrow{font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:var(--gold)}
h1,h2,h3{font-family:Georgia,serif;font-weight:400;line-height:1.18}h1{font-size:clamp(38px,5vw,66px);margin:14px 0 20px;letter-spacing:-.025em}h2{font-size:34px;margin:0 0 12px}h3{font-size:26px;margin:10px 0}
p{margin:10px 0 18px}.hero p{color:var(--muted);max-width:620px}.hero .brief{border-left:1px solid var(--line);padding-left:28px;font-size:14px}
.pills{display:flex;gap:10px;flex-wrap:wrap;margin-top:24px}.pill{font-size:11px;border:1px solid var(--line);padding:6px 12px;border-radius:20px;color:var(--muted)}
.image-button{display:block;border:0;padding:0;width:100%;background:#11120f;cursor:zoom-in}.image-button img{display:block;width:100%;height:auto}.hero-image{border:1px solid #80633c;border-radius:5px;overflow:hidden;box-shadow:0 12px 40px #0005}
.hero-caption{font-size:13px;display:flex;justify-content:space-between;gap:20px;color:var(--muted);padding:12px 0}
section{padding:70px 0 8px}.section-intro{max-width:800px;color:var(--muted);margin-bottom:28px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:26px}
.concept,.reference{border:1px solid var(--line);background:var(--panel);border-radius:5px;overflow:hidden}.card-body{padding:22px 26px}.card-body p{font-size:14px;color:var(--muted)}.card-body .text-link{font-size:12px;display:inline-block;margin-top:15px}details{font-size:13px}summary{cursor:pointer;color:var(--gold)}
.references{grid-template-columns:repeat(3,1fr)}.reference img{height:265px;object-fit:contain;padding:10px}.reference h3{font-size:22px}.reference a{font-size:12px}
.current{grid-template-columns:repeat(4,1fr);gap:18px}.capture{margin:0;border:1px solid var(--line);background:#20211d}.capture img{height:210px;object-fit:contain;padding:8px;background:#10110f}.capture h3{font:13px/1.5 system-ui;margin:12px 14px;color:var(--muted)}
.notes{padding:32px;background:#e7d7ae;color:var(--ink);border-radius:4px}.notes h3{font-size:26px}.notes p,.notes li{font-size:15px}.notes a{color:#5e471d}.notes-grid{display:grid;grid-template-columns:1fr 1fr;gap:36px}.notes ul{padding-left:20px}.notes li{margin-bottom:10px}
.swatches{display:flex;gap:16px;flex-wrap:wrap;margin:26px 0}.swatch{display:flex;align-items:center;gap:10px;font-size:12px;color:var(--muted)}.swatch i{width:24px;height:24px;border-radius:50%;border:1px solid #ffffff30;display:block}
footer{border-top:1px solid var(--line);margin-top:65px;padding:28px 0 50px;font-size:12px;color:var(--muted)}footer .wrap{display:flex;justify-content:space-between;gap:25px}
dialog{width:min(96vw,1800px);max-width:96vw;max-height:96vh;padding:0;border:1px solid #907044;background:#171817;color:var(--text);border-radius:5px}dialog::backdrop{background:#000d}
.dialog-bar{position:sticky;top:0;background:#20211d;padding:12px 18px;display:flex;align-items:center;justify-content:space-between;gap:20px;border-bottom:1px solid var(--line)}
.dialog-bar button{padding:6px 14px;background:#30271f;border:1px solid #907044;border-radius:3px;color:var(--text);cursor:pointer}dialog img{width:100%;height:auto;display:block}
@media(max-width:1000px){.references{grid-template-columns:1fr 1fr}.current{grid-template-columns:repeat(3,1fr)}.hero{gap:24px}nav{gap:13px}}
@media(max-width:720px){header .wrap{display:block}nav{margin-top:10px;flex-wrap:wrap}.hero{grid-template-columns:1fr;padding-top:35px;gap:12px}.hero .brief{padding-left:0;border:0}.grid,.references,.notes-grid{grid-template-columns:1fr}.current{grid-template-columns:1fr 1fr}section{padding-top:45px}.card-body{padding:20px}.hero-caption,footer .wrap{display:block}.reference img{height:260px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
</style>
</head>
<body>
<header><div class="wrap"><span class="brand">D&D Campaign Presenter / Design study</span><nav aria-label="Gallery sections"><a href="#concepts">Concepts</a><a href="#references">Inspiration</a><a href="#current">Current UI</a><a href="#notes">Design notes</a></nav></div></header>
<main class="wrap">
<div class="hero"><div><span class="eyebrow">22 September 2026 · Baldur’s Gate II inspired</span><h1>The campaign<br>workbench.</h1><p>Carved framing. Bronze details. Parchment folios.<br>A more artistic interface for preparing and running your sessions.</p><div class="pills"><span class="pill">6 visual concepts</span><span class="pill">5 reference screens</span><span class="pill">12 current UI captures</span></div></div><div class="brief"><p><strong>One visual family, distinct working surfaces.</strong> A cinematic editor, a practical encounter canvas, a map-led DM view, and quieter book-like forms.</p><p>Research and concept art only. The program’s interface and campaign data have not been changed.</p></div></div>
<div class="hero-image">HERO_IMAGE</div><div class="hero-caption"><span>01 / Campaign workbench — the preparation view</span><span>Click any image to inspect it · Esc closes the viewer</span></div>
<section id="concepts"><span class="eyebrow">The proposed direction</span><h2>Six views of the same toolkit.</h2><p class="section-intro">Each concept maps to existing screens and workflows. Functional notes distinguish preserved behavior from proposed layout additions. Sample artwork and incidental generated copy are illustrative.</p><div class="grid">CONCEPT_CARDS</div></section>
<section id="references"><span class="eyebrow">The visual research</span><h2>What gives BGII its character.</h2><p class="section-intro">Saved screenshots, inspected for composition, materials, navigation and control treatment. These remain research references; the proposed application artwork is original. <a href="reference-study.md">Read the reference study ↗</a></p><div class="grid references">REFERENCE_CARDS</div></section>
<section id="current"><span class="eyebrow">The application today</span><h2>Existing screens, recorded.</h2><p class="section-intro">Actual PyQt widgets rendered offscreen with isolated settings and sample data. Map/token textures are placeholders; this is not the user’s campaign. Some long forms show only their current scroll viewport. <a href="current-ui/README.md">Capture method and limitations ↗</a></p><div class="grid current">CURRENT_CARDS</div></section>
<section id="notes"><span class="eyebrow">From concept to implementation</span><h2>Atmosphere around the work.</h2><div class="swatches">SWATCHES</div><div class="notes"><div class="notes-grid"><div><h3>Preserve what matters</h3><ul><li>Timeline authoring and encounters that return to presentation.</li><li>Hidden/visible separately from active/reserve.</li><li>Session-only clip changes separately from campaign edits.</li><li>Immediate rule overrides and deliberate dialog commits.</li><li>Private DM controls and clean player output.</li></ul></div><div><h3>Start with the shared kit</h3><p>Build reusable controls and modest original frame assets first. Then reorganize the editor and live workspace around the existing signals and state model.</p><p>Reduce ornament at smaller window sizes, measure contrast, keep keyboard focus clear, and validate the complete session workflow on both operator and player displays.</p><p><a href="README.md">Full design brief and functional caveats ↗</a><br><a href="audit-editor.md">Editor / presentation audit ↗</a><br><a href="audit-live-and-dialogs.md">Live controls / dialogs audit ↗</a><br><a href="concepts/prompts.json">Generation prompts ↗</a> · <a href="concepts/revision-prompts.json">Revisions ↗</a></p></div></div></div></section>
</main><footer><div class="wrap"><span>D&D Campaign Presenter · Research & concept package</span><span>Built-in imagegen · Original concept art · Implementation remains a separate phase</span></div></footer>
<dialog id="viewer" aria-labelledby="viewer-title"><div class="dialog-bar"><span id="viewer-title"></span><button type="button" id="close-viewer">Close ×</button></div><img id="viewer-image" alt=""></dialog>
<script>
const viewer=document.getElementById('viewer'), fullImage=document.getElementById('viewer-image'), title=document.getElementById('viewer-title');
document.querySelectorAll('[data-image]').forEach(button=>button.addEventListener('click',()=>{fullImage.src=button.dataset.image;fullImage.alt=button.dataset.title;title.textContent=button.dataset.title;viewer.showModal();}));
document.getElementById('close-viewer').addEventListener('click',()=>viewer.close());
viewer.addEventListener('click',event=>{if(event.target===viewer){const r=viewer.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)viewer.close();}});
</script>
</body></html>'''
swatches = [("Ink","#171817"),("Umber","#30271f"),("Bronze","#907044"),("Pale gold","#d6b879"),("Parchment","#e7d7ae"),("Sage","#8fb79a"),("Crimson","#c27a6d")]
page=page.replace("HERO_IMAGE",image_button("concepts/01-campaign-workbench.png","Campaign workbench","eager")).replace("CONCEPT_CARDS","".join(cards)).replace("REFERENCE_CARDS","".join(ref_cards)).replace("CURRENT_CARDS","".join(captures)).replace("SWATCHES","".join(f'<span class="swatch"><i style="background:{color}"></i>{name} {color}</span>' for name,color in swatches))
(ROOT/"index.html").write_text(page)
print(f"Gallery written: {len(concepts)} concepts, {len(refs)} references, {len(captures)} captures.")
