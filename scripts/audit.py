# -*- coding: utf-8 -*-
"""누락 점검표: 캘린더에 안 보이는 공고가 있을 수 있는 자리를 모두 적는다 (2026-12-22 팀장 지시).
쓰는 법: python3 scripts/audit.py  → 할 일이 없으면 「통과」(종료 0), 있으면 목록(종료 1)."""
import json, os, sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def audit(jcy, sci, now):
    today = now.strftime("%Y-%m-%d")
    out = []
    for name, d in (("정출연", jcy), ("과기", sci)):
        if d.get("updated_at", "")[:10] != today:
            out.append(f"[{name}] 오늘 수집이 안 됨(마지막 {d.get('updated_at')})")
        for i in d.get("pending", []):
            line = f"[{name}] {i['id']} {i['title'][:50]} (마감 {i.get('end')}, 발견 {i.get('found_at')})"
            if i.get("check_note"):
                print("보류(원문으로 확인 안 됨): " + line + " " + i["check_note"])
            else:
                out.append("확인 대기: " + line)
        for q in d.get("review_queue", []):
            out.append(f"[{name}] 새 글 확인: {q['org_short']} {q['title'][:50]} ({q.get('reason')}, 발견 {q.get('found_at')}) {q.get('board', '')}")
        for r in d.get("removed", []):
            if not r.get("checked") and (not r["item"].get("end") or r["item"]["end"] >= today):
                out.append(f"[{name}] 마감 전인데 목록에서 사라짐: {r['item']['id']} {r['item']['title'][:50]} (마감 {r['item'].get('end')}, {r['removed_at']}) {r['item'].get('url')}")
        for k, since in d.get("fail_since", {}).items():
            out.append(f"[{name}] 안 열린 출처: {k} ({since}부터)")
        for i in d.get("items", []):
            if i.get("changed"):
                out.append(f"[{name}] 원문 바뀜: {i['id']} {','.join(sorted(set(i['changed'])))} {i['title'][:40]}")
            if i.get("status") != "마감" and i.get("end") and i["end"] < today:
                out.append(f"[{name}] 마감이 지났는데 접수 중 표시: {i['id']}")
            if i.get("degrees") is None:
                out.append(f"[{name}] 학위가 비어 있음: {i['id']}")
        ids = [i["id"] for i in d.get("items", [])]
        out += [f"[{name}] 같은 공고가 두 번: {x}" for x in sorted({x for x in ids if ids.count(x) > 1})]
        ends = {}
        for i in d.get("items", []):
            if not i.get("end") or i["end"] >= today:
                ends[(i.get("end") or "마감일 없음")[:7]] = ends.get((i.get("end") or "마감일 없음")[:7], 0) + 1
        print(f"{name} 접수 중 공고, 마감 달별: " + ", ".join(f"{k} {v}건" for k, v in sorted(ends.items())))
    return out


if __name__ == "__main__":
    L = lambda f: json.load(open(os.path.join(ROOT, "data", f), encoding="utf-8"))
    todo = audit(L("jcy_calendar.json"), L("sci_calendar.json"), datetime.now(timezone(timedelta(hours=9))))
    print("누락 점검: 통과" if not todo else f"누락 점검: 볼 것 {len(todo)}건\n" + "\n".join(todo))
    sys.exit(1 if todo else 0)
