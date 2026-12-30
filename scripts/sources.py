# -*- coding: utf-8 -*-
"""두 수집기(fetch.py·fetch_sci.py)가 함께 쓰는 출처 읽기와 누락 막기 함수 (2026-12-22 팀장 지시 「계속 계속 누락되는 공고 없도록」)."""
import html, json, re, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

UA = {"User-Agent": "Mozilla/5.0"}
WORDS = re.compile(r"채용|모집|초빙|공고|선발|인턴|연수생|연수연구원")
WORDS_MIXED = re.compile(r"채용|직원\s*모집|초빙|인턴|연수생|연수연구원|원장 모집")  # 입찰·사업 공고가 섞인 게시판
NOISE = re.compile(r"합격자|합격 안내|전형\s*결과|결과\s*(발표|안내|공고)|입찰\s*공고|친인척|채용\s*현황|채용\s*기준|채용\s*(사이트|시스템|홈페이지)|직무기술서|^붙임|\.(pdf|hwpx?|docx?|zip)\b|^채용\s*(공고|정보|안내)$|^인재채용$|^-?\s*PM\(본부장, 단장\) 초빙$", re.I)


def request(url, data=None, headers=None, timeout=25):
    """한 번 실패하면 3초 뒤 한 번만 다시 연다."""
    for last in (False, True):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=dict(UA, **(headers or {}))), timeout=timeout) as r:
                return r.read()
        except Exception:
            if last:
                raise
            time.sleep(3)


def phase(start, end, ended, now):
    """접수 상태를 사이트의 상태 이름이 아니라 접수 시각으로 정한다. 끝났으면 None.
    (2026-12-22: fairy의 접수 전 이름이 beforeApplication인데 다른 이름을 찾아 미리 올라온 공고를 모두 놓쳤다)
    ended: 사이트가 끝났다고 표시했는지. 접수 끝 시각이 없을 때만 쓴다."""
    n = now.strftime("%Y-%m-%d %H:%M:%S")
    s, e = (start or "").replace("T", " ")[:19], (end or "").replace("T", " ")[:19]
    if (e and e < n[:len(e)]) or (not e and ended):
        return None
    return "접수 전" if s and s > n[:len(s)] else "접수 중"


def text(raw):
    for enc in ("utf-8", "euc-kr"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def norm(t):
    """제목 비교용: 띄어쓰기·기호·「공고」만 지운다. 비슷한 다른 공고를 같다고 보지 않게 나머지는 남긴다."""
    t = re.sub(r"^\s*(진행중|종료)?\s*\[[^\]]*\]", "", t or "")
    return re.sub(r"채용|공고|제(?=\d)|[^0-9A-Za-z가-힣]", "", t)


def board_rows(raw, mixed=False):
    """게시판 HTML → [(열쇠, 제목)]. 열쇠는 글 주소·번호라 같은 제목으로 다시 올린 공고도 새 글로 잡힌다."""
    rows, seen = [], set()
    for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", raw, re.S | re.I):
        attr, body = m.groups()
        strong = re.search(r'<strong class="title">(.*?)</strong>', body, re.S)
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<!--.*?-->|<[^>]+>", " ", strong.group(1) if strong else body))).strip()
        if not 6 <= len(t) <= 160 or not (WORDS_MIXED if mixed else WORDS).search(t) or NOISE.search(t):
            continue
        link = html.unescape(" ".join(b for _, _, b in re.findall(r"\b(href|onclick)\s*=\s*([\"'])(.*?)\2", attr, re.S | re.I)))
        link = re.sub(r";jsessionid=[^?&#\s]*|[?&](pageIndex|nPage|page|pageNum|pagesize|article\.offset|articleLimit|tag|rowCnt|no1)=[^&\s]*|javascript:;?|#\S*", "", link).strip()
        if re.search(r"\d{2,}|titleId=", link):
            key = re.sub(r"\s+", "", link)
        else:  # 주소에 번호가 없는 게시판(KOPTI·KRRI 등)은 제목에 같은 줄의 날짜를 붙여, 같은 제목의 새 공고를 가려낸다
            a = max(raw.rfind("<tr", 0, m.start()), raw.rfind("<li", 0, m.start()), m.start() - 3000)
            b = min(x for x in (raw.find("</tr>", m.end()), raw.find("</li>", m.end()), m.end() + 3000) if x > 0)
            key = t + "|" + "~".join(re.findall(r"20\d\d[-.]\s?\d\d?[-.]\s?\d\d?", re.sub(r"<[^>]+>", " ", raw[a:b]))[:3])
        if key not in seen:
            seen.add(key)
            rows.append((key, t))
    return rows


def scan_boards(boards, seen, errors, today, known, make, mixed=()):
    """게시판마다 처음 보는 글을 돌려준다. seen은 고쳐 쓴다. known(기관, 제목)이 참이면 이미 있는 접수 중 공고라 건너뛴다.
    누리집이 다르면 동시에 열고, 같은 누리집은 차례로 연다(선박해양플랜트연구소는 10초 간격)."""
    hosts = {}
    for name, url in boards.items():
        hosts.setdefault(urllib.parse.urlsplit(url).netloc, []).append((name, url))

    def read(group):
        out = []
        for n, (name, url) in enumerate(group):
            if n:
                time.sleep(10 if "kriso" in url else 2)
            try:
                rows = board_rows(text(request(url)), name in mixed)
                if not rows and name not in mixed:
                    raise RuntimeError("채용 글을 하나도 읽지 못함(화면 구조가 바뀌었을 수 있음)")
                out.append((name, url, rows, None))
            except Exception as e:
                out.append((name, url, [], e))
        return out
    queue = []
    with ThreadPoolExecutor(6) as pool:
        for name, url, rows, err in (r for g in pool.map(read, hosts.values()) for r in g):
            if err:
                errors.append(f"{name} 게시판: {err}")
                continue
            old = seen.get(name)
            for key, t in rows:
                if old is not None and key not in old and not known(name, t):
                    queue.append(dict(make(name), title=t, board=url, key=key, reason="누리집 게시판 새 글", found_at=today))
            seen[name] = sorted(set(old or []) | {k for k, _ in rows})[-500:]
    return queue


def load_seen(path):
    """본 글 목록. 열쇠 형식이 바뀌기 전(제목만) 파일이면 새로 시작한다."""
    try:
        d = json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        d = {}
    return d if d.get("_v") == 2 else {"_v": 2}


def active_titles(data, today):
    """접수가 끝나지 않은 공고(공개·대기·제외)의 (기관, 제목) 모음."""
    return {(i["org_short"], norm(i["title"])) for k in ("items", "pending", "excluded") for i in data.get(k, []) if not i.get("end") or i["end"] >= today}


def carry_pending(prev_pending, ids, today, failed):
    """출처가 열리지 않은 날에도 확인 대기 공고가 사라지지 않게 남긴다. failed(공고)가 참이면 그 출처가 안 열린 것."""
    return [i for k, i in prev_pending.items() if k not in ids and (not i.get("end") or i["end"] >= today) and failed(i)]


def removed_log(prev, published, pub, today, now, still=()):
    """마감 전인데 출처 목록에서 없어져 뺀 공고를 30일 남긴다. 점검 때 기관이 정말 내렸는지 본다(checked 표시가 붙으면 끝).
    still: 이번에 확인 대기·제외에 남은 공고 id. 2026-12-30 확인 대기였던 KIMM-25가 06:54 수집에서 fairy 목록에 잠깐 빠져
    흔적 없이 지워졌다(09:57 다시 수집하니 돌아옴). 그래서 확인 대기 공고가 사라진 것도 여기에 남긴다."""
    ids = {i["id"] for i in pub} | set(still)
    limit = (now - timedelta(days=30)).strftime("%Y-%m-%d")
    log = [r for r in prev.get("removed", []) if r["removed_at"] >= limit and r["item"]["id"] not in ids]
    have = {r["item"]["id"] for r in log}
    cand = list(published.values()) + [i for i in prev.get("pending", []) if i["id"] not in published]
    for i in cand:
        if i["id"] not in ids and i["id"] not in have and (not i.get("end") or i["end"] >= today):
            log.append({"removed_at": today, "item": i})
    return log


def fail_since(prev, errors, today):
    """출처마다 언제부터 안 열렸는지. 열리면 지워진다."""
    old = prev.get("fail_since", {})
    return {k: old.get(k, today) for k in sorted({e.split(":")[0] for e in errors})}


def recruiter(prefix, now):
    """신형 recruiter.co.kr: 접수 중·접수 전 공고 [(번호, 제목, 시작, 끝, 상태, 주소)]"""
    body = {"pageableRq": {"page": 1, "size": 100, "sort": ["CREATED_DATE_TIME"]}, "filter": {"keyword": "", "tagSnList": [], "jobGroupSnList": [], "careerTypeList": [], "regionSnList": [], "submissionStatusList": [], "openStatusList": [], "resumeLanguageTypeList": []}}
    host = f"{prefix}.recruiter.co.kr"
    d = json.loads(request("https://api-recruiter.recruiter.co.kr/position/v1/jobflex", json.dumps(body).encode(),
                           {"Content-Type": "application/json", "prefix": host, "Origin": f"https://{host}", "Referer": f"https://{host}/"}))
    if "list" not in d:
        raise RuntimeError("목록 칸이 없음")
    out = []
    for x in d["list"]:
        st = phase(x.get("startDateTime"), x.get("endDateTime"), x.get("submissionStatus") == "POST_SUBMISSION", now)
        if st:
            out.append((x["positionSn"], x["title"].strip(), (x.get("startDateTime") or "")[:10] or None, (x.get("endDateTime") or "")[:10] or None, st, f"https://{host}/career/jobs/{x['positionSn']}"))
    return out


def recruiter_old(prefix, sn, now):
    """구형 recruiter.co.kr"""
    host = f"https://{prefix}.recruiter.co.kr"
    d = json.loads(text(request(f"{host}/appsite/company/getMainView", f"appsiteSn={sn}&settingType=F".encode(),
                                {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest", "Referer": f"{host}/appsite/company/index"})))
    found = {}

    def walk(o):
        if isinstance(o, dict):
            if o.get("jobnoticeName") and (o.get("jobnoticeSn") or -1) > 0:
                found[o["jobnoticeSn"]] = o
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(d)
    if not found:
        raise RuntimeError("공고를 하나도 읽지 못함")
    out = []
    for n, x in found.items():
        s, e = x.get("applyStartDate") or "", x.get("applyEndDate") or ""
        if e and e < now.strftime("%Y-%m-%d %H:%M:%S"):
            continue
        out.append((n, x["jobnoticeName"].strip(), s[:10] or None, e[:10] or None, "접수 전" if s > now.strftime("%Y-%m-%d %H:%M:%S") else "접수 중",
                    f"{host}/app/jobnotice/view?systemKindCode=MRS2&jobnoticeSn={n}"))
    return out


def kiost(now):
    d = json.loads(request("https://app.fairyhr.com/api/company/announcements", headers={"Authorization": "Bearer", "workspace": "kiost", "Origin": "https://kiost.fairyhr.com", "Referer": "https://kiost.fairyhr.com/", "Accept": "application/json"}))
    out = []
    for x in d:
        st = phase(x.get("applicationBeginAt"), x.get("applicationEndAt"), x.get("applicationStatus") == "afterApplication", now)
        if st and x.get("projectDivision") != "always":
            out.append((x["id"], x["title"].strip(), (x.get("applicationBeginAt") or "")[:10] or None, (x.get("applicationEndAt") or "")[:10] or None, st, f"https://kiost.fairyhr.com/announcement/detail/{x['id']}"))
    return out
