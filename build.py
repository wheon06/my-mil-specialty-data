"""병무청 '모집병 군지원 접수현황' API에서 공군 전문기술병, 육군 기술행정병, 해군 병, 해병대 병의 최근 회차만 골라 mojip.json을 만든다.

사용법: DATA_GO_KR_KEY=... python3 build.py
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

URL = "https://apis.data.go.kr/1300000/MJBGJWJeopSuHH4/list"
SOURCE = "공공데이터포털 병무청_모집병 군지원 접수현황"
ROWS = 1000
TRIES = 5
ROUNDS = 4
KST = timezone(timedelta(hours=9))


def fetch(key, page):
    query = urllib.parse.urlencode({"serviceKey": key, "pageNo": page, "numOfRows": ROWS})
    problem = ""
    for n in range(TRIES):
        try:
            with urllib.request.urlopen(f"{URL}?{query}", timeout=20) as r:
                root = ET.fromstring(r.read())
            code = root.findtext(".//resultCode")
            if code == "00":
                items = [{c.tag: (c.text or "").strip() for c in i} for i in root.iter("item")]
                return int(root.findtext(".//totalCount")), items
            problem = f"API 오류 {code or root.findtext('.//returnReasonCode')}"
        except Exception as e:  # 예외 문구에는 인증키가 든 주소가 섞일 수 있어서 종류만 적는다
            problem = f"{type(e).__name__} {getattr(e, 'code', '')}".strip()
        time.sleep(1 + n)
    sys.exit(f"{page}쪽을 받지 못했다: {problem}")


def spec_key(item):
    """앱이 쓰는 (군, 직종 이름이나 특기번호). 앱에 없는 모집은 None"""
    gun, kind = item.get("gunGbnm", ""), item.get("mojipGbnm", "")
    if "공군" in gun and "전문기술" in kind:
        return "air", item.get("gsteukgiNm", "")
    if "해군" in gun and "일반기술" in kind:
        return "navy", item.get("gsteukgiNm", "")
    if "해병" in gun and "일반기술" in kind:
        return "marine", item.get("gsteukgiNm", "")
    digits = "".join(c for c in item.get("gsteukgiCd", "") if c.isdigit())
    if "육군" in gun and "기술행정" in kind and len(digits) == 6:
        return "army", f"{digits[:3]}.{digits[3:]}"
    return None


def build(items):
    groups = {"air": {}, "army": {}, "navy": {}, "marine": {}}
    for i in items:
        key = spec_key(i)
        start, end = i.get("jeopsuSjdtm", "")[:8], i.get("jeopsuJrdtm", "")[:8]
        try:
            year, rnd = int(i["mojipYy"]), int(i["mojipTms"])
            recruit, applied = (int(float(i.get(k) or 0)) for k in ("seonbalPcnt", "jeopsuPcnt"))
        except (KeyError, ValueError):
            continue
        # 109회차처럼 100이 넘는 번호는 추가모집이라 정기 회차와 순서를 비교할 수 없다
        if not key or not key[1] or len(start) != 8 or len(end) != 8 or rnd > 100:
            continue
        rounds = groups[key[0]].setdefault(key[1], {})
        old = rounds.get((year, rnd))
        if old:  # 입영부대나 입영월로 나뉜 줄은 한 회차로 더한다
            recruit, applied, start, end = recruit + old[2], applied + old[3], min(start, old[4]), max(end, old[5])
        rounds[year, rnd] = [year, rnd, recruit, applied, start, end]
    return {gun: {name: [r[k] for k in sorted(r, reverse=True)[:ROUNDS]] for name, r in sorted(specs.items())} for gun, specs in groups.items()}


def main():
    key = urllib.parse.unquote(os.environ["DATA_GO_KR_KEY"].strip())
    total, items = fetch(key, 1)
    for page in range(2, (total + ROWS - 1) // ROWS + 1):
        items += fetch(key, page)[1]
    if len(items) < total:
        sys.exit(f"덜 받아졌다: {len(items)}/{total}")
    data = build(items)
    print(f"전체 {total}건, 공군 {len(data['air'])}개 직종, 육군 {len(data['army'])}개 특기, 해군 {len(data['navy'])}개 계열, 해병대 {len(data['marine'])}개 계열")
    if not all(data.values()):
        kinds = sorted({(i.get("gunGbnm"), i.get("mojipGbnm")) for i in items}, key=str)
        sys.exit(f"한 군의 자료가 없어서 저장하지 않았다. 모집 구분: {kinds}")
    out = {"updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "source": SOURCE, **data}
    with open("mojip.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
