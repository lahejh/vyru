"""The chain of a job, readable end to end (the prompt check agreed on 26 Nov 2026): what was asked (or what the
chapter's panel plan said) → Gemma's answer → each exact prompt sent to a model → the result and its checks. Built
from what each result keeps in its recipe; nothing is sent anywhere. Used by the real checks (chains.txt beside the
pictures) so Claude can read where something got lost, changed or made up."""
from __future__ import annotations

import json
from pathlib import Path


def _short(v, n=900) -> str:
    text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return text if len(text) <= n else text[:n] + " …"


def item_chain(app, iid: str, depth: int = 0) -> list[str]:
    item = app.library.get(iid) or app.library.get(iid, deleted=True)
    if not item:
        return [f"{'  ' * depth}(item {iid} is gone)"]
    r = item.get("recipe") or {}
    pad = "  " * depth
    out = [f"{pad}== {item['name']} [{item['kind']}]"]
    asked = r.get("asked") or {}
    if r.get("source"):
        out.append(f"{pad}  panel plan: {_short(r['source'])}")
    if r.get("read"):
        out.append(f"{pad}  Gemma read: {_short(r['read'])}")
    if asked:
        out.append(f"{pad}  asked: {_short({k: v for k, v in asked.items() if k not in ('checks', 'poll')})}")
    if r.get("gemma_shots"):
        out.append(f"{pad}  Gemma's shots: {_short(r['gemma_shots'], 1500)}")
    if r.get("shots"):
        out.append(f"{pad}  shots used: {_short(r['shots'], 1500)}")
    for key, label in (("layout_prompt", "layout prompt"), ("prompt", "prompt"), ("motion", "motion prompt"),
                       ("negative", "negative")):
        if r.get(key):
            out.append(f"{pad}  {label} ({r.get('model') or r.get('workflow') or '?'}): {_short(r[key], 1500)}")
    if r.get("references"):
        out.append(f"{pad}  reference pictures: {[Path(x).name for x in r['references']]}")
    if r.get("face"):
        out.append(f"{pad}  taught face: {r['face']}")
    if r.get("first_frame"):
        out.append(f"{pad}  first frame: {Path(r['first_frame']).name}")
    files = [Path(f).name for fs in (item.get("files") or {}).values() for f in fs]
    out.append(f"{pad}  result: {files}")
    checks = (item.get("data") or {}).get("checks")
    if checks:
        out.append(f"{pad}  checks: ok={checks.get('ok')} why={_short(checks.get('why') or [], 400)}")
    for sub in (r.get("parts") or [])[:20]:   # a long video's own clips and stills
        if sub != iid:
            out += item_chain(app, sub, depth + 1)
    return out


def job_chain(app, jid: str) -> str:
    job = app.jobs.get(jid)
    if not job:
        return f"(job {jid} is gone)"
    lines = [f"### {job['title']} — {job['state']}" + (f": {job.get('error_plain')}" if job.get("error_plain") else "")]
    for st in job["steps"]:
        lines.append(f"- step {st['block']} [{st['state']}] params: {_short({k: v for k, v in (st.get('params') or {}).items() if k != 'poll'}, 600)}")
        res = st.get("result") or {}
        for iid in (res.get("items") or [])[:1] if st["block"] == "video.long" else (res.get("items") or []):
            lines += item_chain(app, iid, 1)
    return "\n".join(lines)


def chapter_chain(app, store, n: int) -> str:
    """A webtoon chapter: each panel's plan, then every version's prompts, checks and Gemma's story check."""
    sb = store.storyboard(n) or {}
    lines = [f"### Chapter {n}: {len(sb.get('panels') or [])} panels"]
    for i, p in enumerate(sb.get("panels") or []):
        lines.append(f"PANEL {i + 1}: {_short({k: p.get(k) for k in ('shot', 'characters', 'action', 'setting', 'dialogue') if p.get(k)})}")
        for k, v in enumerate(p.get("versions") or []):
            lines.append(f"  version {k + 1}{' (chosen)' if k == p.get('chosen', 0) else ''}: story check {_short(v.get('story'), 400)}")
            if v.get("item"):
                lines += item_chain(app, v["item"], 2)
    return "\n".join(lines)
