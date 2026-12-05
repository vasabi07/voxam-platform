"""Email the student a short summary of their exam report once correction has finished.

Called by tasks/correction.py after the report is saved. Sends through Resend's HTTP API (the same service the
Next.js app uses for welcome and payment emails) to the address on the student's User row.

Never raises: a failed email must not fail or retry the correction task (the report is already saved and
visible on the site). Sent at most once per exam session (Redis SET NX), so a correction retry does not send
a second copy.

Environment:
- RESEND_API_KEY      required; without it the email is skipped with a log line.
- RESEND_FROM_EMAIL   sender, default "VOXAM <reports@voxam.in>"; its domain must be verified in Resend.
- APP_URL             site for the report link, default https://www.voxam.in.
"""
from __future__ import annotations

import html
import os

import httpx

RESEND_URL = "https://api.resend.com/emails"
DEFAULT_FROM = "VOXAM <reports@voxam.in>"
DEFAULT_APP_URL = "https://www.voxam.in"
SENT_KEY = "report_emailed:{exam_id}"
SENT_TTL_S = 30 * 24 * 3600

# Same accents as the site: CLAT amber, workspace blue.
ACCENT = {"CLAT": "#E8C547", "WORKSPACE": "#5B8DEF"}


def _lookup(exam_id: str, user_id: str) -> dict | None:
    """Email, name, product and document title for this session, from Postgres (Supabase)."""
    from supabase import create_client

    sb = create_client(os.environ["NEXT_PUBLIC_SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    user = sb.table("User").select("email,name").eq("id", user_id).limit(1).execute().data
    if not user or not user[0].get("email"):
        return None
    session = (
        sb.table("ExamSession").select("product,documentId").eq("id", exam_id).limit(1).execute().data or [{}]
    )[0]
    title = None
    if session.get("documentId"):
        doc = sb.table("Document").select("title,fileName").eq("id", session["documentId"]).limit(1).execute().data
        if doc:
            title = doc[0].get("title") or doc[0].get("fileName")
    return {
        "email": user[0]["email"],
        "name": (user[0].get("name") or "").split(" ")[0] or None,
        "product": session.get("product") or "WORKSPACE",
        "title": title,
    }


def build_email(*, name: str | None, product: str, title: str | None, score: float, grade: str,
                summary: str, weaknesses: list[str], recommendations: list[str], link: str) -> tuple[str, str, str]:
    """Return (subject, html, text). Plain layout: score, two things to work on, one next step, a link."""
    accent = ACCENT.get(product, ACCENT["WORKSPACE"])
    subject_title = title or ("your CLAT exam" if product == "CLAT" else "your exam")
    subject = f"Your report for {subject_title}: {round(score)}%"
    work_on = [w for w in weaknesses if w][:2]
    next_step = next((r for r in recommendations if r), None)
    # Keep the summary to its first two sentences; the full text is on the site.
    short = " ".join(summary.replace("\n", " ").split(". ")[:2]).strip()
    if short and not short.endswith("."):
        short += "."

    e = html.escape
    items = "".join(f'<li style="margin:0 0 8px">{e(w)}</li>' for w in work_on)
    body = f"""<!doctype html>
<html><body style="margin:0;background:#0A0A0A;font-family:Inter,Helvetica,Arial,sans-serif;color:#F2F2F2">
<div style="max-width:560px;margin:0 auto;padding:32px 24px">
  <div style="font-weight:900;letter-spacing:0.15em;font-size:16px">VO<span style="color:{accent}">X</span>AM</div>
  <div style="height:1px;background:{accent};margin:14px 0 28px"></div>
  <div style="font-size:11px;letter-spacing:0.2em;text-transform:uppercase;color:{accent};font-weight:600">Exam report</div>
  <div style="font-size:22px;font-weight:300;margin:8px 0 2px">{e(title or subject_title)}</div>
  <div style="font-size:56px;font-weight:200;line-height:1.1;margin:18px 0 4px">{round(score)}<span style="font-size:24px;color:#BFBFBF">%</span></div>
  <div style="font-size:14px;color:#BFBFBF;margin-bottom:24px">Grade {e(grade)}</div>
  {f'<p style="font-size:15px;line-height:1.7;margin:0 0 24px">{e(short)}</p>' if short else ''}
  {f'<div style="font-size:11px;letter-spacing:0.2em;text-transform:uppercase;color:#7A7A7A;margin-bottom:10px">To work on</div><ul style="padding-left:18px;margin:0 0 24px;font-size:15px;line-height:1.6">{items}</ul>' if items else ''}
  {f'<div style="font-size:11px;letter-spacing:0.2em;text-transform:uppercase;color:#7A7A7A;margin-bottom:10px">Before next time</div><p style="font-size:15px;line-height:1.6;margin:0 0 28px">{e(next_step)}</p>' if next_step else ''}
  <a href="{e(link)}" style="display:inline-block;background:{accent};color:{'#0A0A0A' if product == 'CLAT' else '#FFFFFF'};text-decoration:none;font-weight:600;font-size:14px;padding:12px 22px;border-radius:999px">Read the full report</a>
  <p style="font-size:12px;color:#7A7A7A;margin-top:32px">{'Hi ' + e(name) + ', you' if name else 'You'} are getting this because you finished an exam on VOXAM.</p>
</div></body></html>"""

    lines = [f"Exam report: {title or subject_title}", f"Score: {round(score)}% (grade {grade})", ""]
    if short:
        lines += [short, ""]
    if work_on:
        lines += ["To work on:"] + [f"- {w}" for w in work_on] + [""]
    if next_step:
        lines += ["Before next time:", next_step, ""]
    lines += [f"Full report: {link}"]
    return subject, body, "\n".join(lines)


def send_report_email(*, exam_id: str, user_id: str, report, redis_client=None) -> bool:
    """Send the report email for this session. Returns True if Resend accepted it. Never raises."""
    try:
        api_key = os.getenv("RESEND_API_KEY")
        if not api_key:
            print(f"✉️  Report email skipped for {exam_id}: RESEND_API_KEY not set")
            return False
        if redis_client is not None and not redis_client.set(SENT_KEY.format(exam_id=exam_id), "1", nx=True, ex=SENT_TTL_S):
            print(f"✉️  Report email already sent for {exam_id}")
            return False

        info = _lookup(exam_id, user_id)
        if not info:
            print(f"✉️  Report email skipped for {exam_id}: no email on the user row")
            return False

        link = f"{os.getenv('APP_URL', DEFAULT_APP_URL).rstrip('/')}/exam/{exam_id}/results"
        subject, body, text = build_email(
            name=info["name"], product=info["product"], title=info["title"],
            score=float(report.total_score), grade=_grade(report.total_score),
            summary=report.overall_feedback or "", weaknesses=list(report.weaknesses or []),
            recommendations=list(report.study_recommendations or []), link=link,
        )
        resp = httpx.post(
            RESEND_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={"from": os.getenv("RESEND_FROM_EMAIL", DEFAULT_FROM), "to": [info["email"]],
                  "subject": subject, "html": body, "text": text},
            timeout=15,
        )
        if resp.status_code >= 300:
            # Let a later retry try again (e.g. after the sender domain is verified).
            if redis_client is not None:
                redis_client.delete(SENT_KEY.format(exam_id=exam_id))
            print(f"✉️  Report email for {exam_id} rejected by Resend: {resp.status_code} {resp.text[:200]}")
            return False
        print(f"✉️  Report email sent for {exam_id}")
        return True
    except Exception as e:  # never fail the correction task over an email
        print(f"✉️  Report email for {exam_id} failed: {type(e).__name__}: {e}")
        return False


def _grade(score: float) -> str:
    # Same bands as tasks/correction.py uses for CorrectionReport.grade.
    for cut, g in ((90, "A+"), (80, "A"), (70, "B+"), (60, "B"), (50, "C"), (40, "D")):
        if score >= cut:
            return g
    return "F"
