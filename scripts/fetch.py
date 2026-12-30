# -*- coding: utf-8 -*-
"""정출연 25곳 채용 공고 수집 (API 키·로그인·브라우저 없이).
- 24곳: https://{sub}.fairy.im/api/company/announcements
- KARI: https://kari.applyin.co.kr/jobs (Accept: application/json)
- NST 공동채용: https://onest.fairy.im/api/company/announcements (기관 목록에 없는 것만 보탬)
- fairy 목록이 비거나 상시 인재풀만 있는 곳(KRRI·KFRI·KIMS·KFE·NIGT·KIER)은 누리집 게시판에서 새 글만 찾아 review_queue에 넣는다.
결과: data/jcy_calendar.json, 상태: data/seen_boards.json
클로드 점검에서 뺀 공고(excluded)는 다시 pending에 넣지 않고, pending의 check_note는 다음 수집 때도 남긴다.
이번 달에 마감된 공개 공고(items)는 status "마감"으로 달이 바뀔 때까지 남긴다.
"""
import json, os, re, sys, time, urllib.request, html
from datetime import datetime, timezone, timedelta
from sources import active_titles, carry_pending, fail_since, load_seen, norm, phase, removed_log, scan_boards

KST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "Mozilla/5.0 (careerpeak-calendar; +https://www.careerpeak.co.kr)"}
FAIRY = {"kist": "KIST", "kbsi": "KBSI", "kasi": "KASI", "kribb": "KRIBB", "kisti": "KISTI", "kiom": "KIOM", "kitech": "KITECH", "etri": "ETRI", "nsr": "NSR", "kict": "KICT", "krri": "KRRI", "kriss": "KRISS", "kfri": "KFRI", "wikim": "WIKIM", "kigam": "KIGAM", "kimm": "KIMM", "kims": "KIMS", "kier": "KIER", "keri": "KERI", "krict": "KRICT", "kit": "KIT", "kaeri": "KAERI", "kfe": "KFE", "nigt": "NIGT", "nst": "NST"}  # nst = 국가과학기술연구회 본부
NST_PREFIX = {"기초연": "KBSI", "ETRI": "ETRI", "한국원자력연구원": "KAERI", "원자력연": "KAERI", "생명연": "KRIBB", "지자연": "KIGAM", "건설연": "KICT", "녹색연": "NIGT", "국보연": "NSR", "화학연": "KRICT", "표준연": "KRISS", "KISTI": "KISTI", "전기연": "KERI", "재료연": "KIMS", "철도연": "KRRI", "김치연": "WIKIM", "한국생산기술연구원": "KITECH", "생기원": "KITECH", "한의학연": "KIOM", "식품연": "KFRI", "기계연": "KIMM", "에너지연": "KIER", "핵융합연": "KFE", "독성연": "KIT", "천문연": "KASI", "KIST": "KIST"}
# fairy에 안 올리고 누리집에만 올리는 공고(예: KIST 사무국장 초빙)를 잡으려고 게시판도 모두 본다. 「NST소관」은 소관 기관 공고가 모이는 곳이라 이중 확인용이다.
BOARDS = {
    "KIST": "https://kist.re.kr/ko/notice/employment-announcement.do",
    "KASI": "https://www.kasi.re.kr/kor/post/recruitNotice",
    "KRIBB": "https://www.kribb.re.kr/kor/sub03/sub03_01_01.jsp",
    "KIOM": "https://kiom.re.kr/board.es?mid=a10503020000&bid=0038",
    "ETRI": "https://www.etri.re.kr/kor/bbs/list.etri?b_board_id=ETRI39",
    "KICT": "https://www.kict.re.kr/announcementRecruitWeb/getAnnouncementRecruitList.es?mid=a10513030000",
    "KRISS": "https://www.kriss.re.kr/board.es?mid=a10502020000&bid=0006",
    "WIKIM": "https://www.wikim.re.kr/board.es?mid=a10403020000&bid=0010",
    "KIGAM": "https://www.kigam.re.kr/board.es?mid=a10705030000&bid=0029",
    "KIMM": "https://www.kimm.re.kr/sub050301",
    "KIMM기간제": "https://www.kimm.re.kr/sub050302",
    "KAERI": "https://www.kaeri.re.kr/board?menuId=MENU00428",
    "KRRI": "https://www.krri.re.kr/web/contents/krri030502.do",
    "KFRI": "https://kfri.re.kr/web/board/13/postList",
    "KIMS": "https://www.kims.re.kr/v17/bbx/board.php?bx_table=03_05",
    "KFE": "https://www.kfe.re.kr/board.es?mid=a10304010000&bid=0013",
    "NIGT": "https://www.nigt.re.kr/gtck/recruit.do",
    "KIER": "https://www.kier.re.kr/board?menuId=MENU00459",
    "NST": "https://www.nst.re.kr/www/selectBbsNttList.do?bbsNo=15&key=56",
    "NST소관": "https://www.nst.re.kr/www/selectBbsNttList.do?key=61&bbsNo=19",
}


def get(url, accept=None):
    h = dict(UA)
    if accept:
        h["Accept"] = accept
        h["X-Requested-With"] = "XMLHttpRequest"
    req = urllib.request.Request(url, headers=h)
    for last in (False, True):  # 한 번 실패하면 3초 뒤 한 번만 다시 연다
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read()
        except Exception:
            if last:
                raise
            time.sleep(3)


def category(t):
    if "비정규" in t:
        return "비정규·기타"
    if re.search(r"정규직|정직원", t):
        return "정규직"
    if re.search(r"박사후|석사후|연수연구원|post-?doc|포닥", t, re.I):
        return "박사후·연수연구원"
    if re.search(r"인턴|연수생|연수직|현장실습", t):
        return "인턴·연수"
    if re.search(r"기간제|계약직|위촉|육아휴직|대체인력|인재풀|별정직|특수사업직|무기계약", t):
        return "비정규·기타"
    if re.search(r"공개채용|신입직원|공개경쟁|공동채용|직원 채용", t):
        return "정규직"
    return "기타"


def job_types(t):
    out = []
    if re.search(r"연구직|연구분야|연구 분야|연구\s*,", t):
        out.append("연구")
    if re.search(r"기술직|기능직|기술\s*\)", t):
        out.append("기술")
    if re.search(r"행정|경영", t):
        out.append("행정")
    return out


def day(s):
    return s[:10] if s else None


def applyin_day(s):
    """applyin 시각 → 한국 날짜. 시간대 표시가 없으면 이미 한국 시각이다(2026-12-22 KARI 공고문 「1.5. 18:00까지」와 목록 값 대조)."""
    if not s:
        return None
    if s.endswith("Z"):
        return datetime.fromisoformat(s[:-1].split(".")[0] + "+00:00").astimezone(KST).strftime("%Y-%m-%d")
    return s[:10]


def source_failed(i, errors):
    """그 공고의 출처가 이번 수집에서 열리지 않았는지."""
    key = {"nst": "NST:", "alio": "ALIO:", "recruiter": i["org_short"] + " recruiter:"}.get(i.get("source"), i["org_short"] + (" applyin:" if i.get("source") == "applyin" and i.get("group") else ":"))
    return any(e.startswith(key) for e in errors)


def keep_closing(i, today, errors):
    """이번 수집 목록에 없는 공개 공고 가운데 남길 것을 돌려준다. 남기지 않을 것은 None.
    - 출처가 열리지 않은 날: 아직 마감 전(마감 당일·마감일 없음 포함)이면 지난 내용을 그대로 둔다(팀장 지시 2026-12-22).
    - 마감 당일(end == today)에 원문이 먼저 닫힘: 「마감」으로 남긴다(팀장 지시 2026-12-22).
    - 마감일이 지남: 이번 달에 마감된 것만 「마감」으로 남긴다.
    - 출처는 열렸는데 마감 전 공고가 목록에 없음: 기관이 내린 것으로 보고 뺀다."""
    end = i.get("end")
    if (not end or end >= today) and source_failed(i, errors):
        return dict(i)
    if not end or end > today or end[:7] != today[:7]:
        return None
    return dict(i, status="마감")


def main():
    orgs = {o["short"]: o["name"] for o in json.load(open(os.path.join(ROOT, "data/orgs.json"), encoding="utf-8"))["orgs"]}
    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    items, errors = [], []
    seen_keys = set()
    for sub, short in FAIRY.items():
        try:
            d = json.loads(get(f"https://{sub}.fairy.im/api/company/announcements"))
        except Exception as e:
            errors.append(f"{short}: {e}")
            continue
        for x in d:
            st = phase(x.get("applicationBeginAt"), x.get("applicationEndAt"), x.get("applicationStatus") == "afterApplication", now)
            if not st:
                continue
            if x.get("projectDivision") == "always":
                continue
            t = x["title"].strip()
            it = {"id": f"{'NST본부' if short == 'NST' else short}-{x['id']}", "org": orgs.get(short, short), "org_short": short, "title": t,
                  "category": category(t), "job_types": job_types(t), "degrees": None,
                  "start": day(x.get("applicationBeginAt")), "end": day(x.get("applicationEndAt")),
                  "status": st,
                  "url": f"https://{sub}.fairy.im/announcement/detail/{x['id']}", "source": "fairy"}
            items.append(it)
            seen_keys.add((short, it["start"], it["end"]))
        time.sleep(2)
    # NST 공동채용: 기관 목록에 없는 것만
    try:
        for x in json.loads(get("https://onest.fairy.im/api/company/announcements")):
            st = phase(x.get("applicationBeginAt"), x.get("applicationEndAt"), x.get("applicationStatus") == "afterApplication", now)
            if not st or x.get("projectDivision") == "always":
                continue
            t = x["title"].strip()
            m = re.match(r"\s*\(([^)]*)\)", t)
            short = NST_PREFIX.get(m.group(1).strip()) if m else None
            if not short:
                continue
            key = (short, day(x.get("applicationBeginAt")), day(x.get("applicationEndAt")))
            if key in seen_keys:
                continue
            items.append({"id": f"NST-{x['id']}", "org": orgs.get(short, short), "org_short": short, "title": t,
                          "category": category(t), "job_types": job_types(t), "degrees": None,
                          "start": key[1], "end": key[2], "status": st,
                          "url": f"https://onest.fairy.im/announcement/detail/{x['id']}", "source": "nst"})
            seen_keys.add(key)
    except Exception as e:
        errors.append(f"NST: {e}")
    time.sleep(2)
    # KARI
    try:
        for x in json.loads(get("https://kari.applyin.co.kr/jobs", accept="application/json"))["data"]:
            st = phase(x.get("start"), x.get("end"), (x.get("status") or {}).get("code") not in ("ing", "ready", "wait"), now)
            if not st:
                continue
            t = x["title"].strip()
            items.append({"id": f"KARI-{x['id']}", "org": orgs.get("KARI", "한국항공우주연구원"), "org_short": "KARI", "title": t,
                          "category": category(t), "job_types": job_types(t), "degrees": None,
                          "start": applyin_day(x.get("start")), "end": applyin_day(x.get("end")), "status": st,
                          "url": f"https://kari.applyin.co.kr/jobs/{x['id']}", "source": "applyin"})
    except Exception as e:
        errors.append(f"KARI: {e}")
    items = [i for i in items if not i["end"] or i["end"] >= today]
    # 공개(items)와 확인 대기(pending) 나누기: 클로드가 보충해 공개한 항목만 items에 남긴다
    cp0 = os.path.join(ROOT, "data/jcy_calendar.json")
    prev0 = json.load(open(cp0, encoding="utf-8")) if os.path.exists(cp0) else {}
    published = {i["id"]: i for i in prev0.get("items", []) if i.get("checked_by")}
    prev_pending = {i["id"]: i for i in prev0.get("pending", [])}
    excluded = {i["id"]: i for i in prev0.get("excluded", [])}  # 클로드가 점검에서 뺀 공고(대표님 지시로 넣지 않는 직종 등)
    pub, pend = [], []
    for it in items:
        if it["id"] in published:
            keep = dict(published[it["id"]])
            for k in ("title", "start", "end", "status", "url"):
                if keep.get(k) != it[k]:
                    keep.setdefault("changed", []).append(k)
                keep[k] = it[k]
            pub.append(keep)
        elif it["id"] in excluded:
            continue
        else:
            reasons = ["지원 학위 확인 필요"]
            if not it["start"] or not it["end"]:
                reasons.append("접수 기간 없음")
            if it["category"] == "기타":
                reasons.append("종류 분류 안 됨")
            if not it["job_types"]:
                reasons.append("직군 제목에 없음")
            it["reasons"] = reasons
            it["found_at"] = prev_pending.get(it["id"], {}).get("found_at", today)
            if prev_pending.get(it["id"], {}).get("check_note"):
                it["check_note"] = prev_pending[it["id"]]["check_note"]
            pend.append(it)
    # 이번 달에 마감된 공개 공고는 달이 바뀔 때까지 남긴다(위젯이 달력에 회색으로만 그림, 대표님 지시 2026-11-10)
    pub_ids = {i["id"] for i in pub}
    for i in published.values():
        if i["id"] in pub_ids:
            continue
        if i.get("source") == "board" and (not i.get("end") or i["end"] >= today):  # 점검이 누리집 게시판에서 직접 넣은 공고는 마감일까지 남긴다
            pub.append(i)
            continue
        keep = keep_closing(i, today, errors)
        if keep:
            pub.append(keep)
    pend += carry_pending(prev_pending, pub_ids | {i["id"] for i in items} | set(excluded), today, lambda i: source_failed(i, errors))
    items = sorted(pub, key=lambda i: (i["end"] or "9999", i["org_short"]))
    pend.sort(key=lambda i: (i["end"] or "9999", i["org_short"]))
    excl = sorted((x for x in excluded.values() if not x.get("end") or x["end"] >= today), key=lambda i: (i.get("end") or "9999", i.get("org_short", "")))
    # 누리집 게시판 새 글 → review_queue
    sp = os.path.join(ROOT, "data/seen_boards.json")
    seen = load_seen(sp)
    act = active_titles({"items": items, "pending": pend, "excluded": excl}, today)
    names = {n for _, n in act}

    def known(name, t):
        return norm(t) in names if name == "NST소관" else (re.sub(r"[^A-Z]", "", name), norm(t)) in act

    def make(name):
        short = "NST" if name == "NST소관" else re.sub(r"[^A-Z]", "", name)
        return {"org_short": short, "org": "NST 소관기관(제목으로 확인)" if name == "NST소관" else orgs.get(short, short)}
    queue = scan_boards(BOARDS, seen, errors, today, known, make)
    json.dump(seen, open(sp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    cp = os.path.join(ROOT, "data/jcy_calendar.json")
    prev = json.load(open(cp, encoding="utf-8")) if os.path.exists(cp) else {}
    old_q = [q for q in prev.get("review_queue", []) if q.get("found_at", "") >= (now - timedelta(days=30)).strftime("%Y-%m-%d")]
    out = {"version": 2, "updated_at": now.isoformat(timespec="seconds"), "month": now.strftime("%Y-%m"),
           "note": "캘린더는 items만 띄운다. items = 클로드가 공고 원문으로 학위·직군을 확인해 공개한 것(checked_by 있음). pending = 자동 수집했지만 확인 전. review_queue = 누리집 게시판 새 글(확인 전). errors = 열리지 않은 출처(클로드가 다른 길로 확인). excluded = 클로드가 점검에서 뺀 공고(다시 수집하지 않음).",
           "items": items, "pending": pend, "review_queue": old_q + queue, "errors": errors, "excluded": excl,
           "removed": removed_log(prev0, published, items, today, now, {i["id"] for i in pend} | {i["id"] for i in excl}), "fail_since": fail_since(prev0, errors, today)}
    json.dump(out, open(cp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"items {len(items)}, pending {len(pend)} (정규직 {sum(i['category']=='정규직' for i in pend)}), review_queue +{len(queue)}, errors {len(errors)}, excluded {len(excl)}")
    for e in errors:
        print("  error:", e)


if __name__ == "__main__":
    main()
