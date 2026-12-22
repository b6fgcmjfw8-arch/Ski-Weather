"""Every event on Sunshine's calendar for the next two weeks, read from the page itself.

Claude only adds a few words to each (pipeline/summary.py): the list, dates and times come
from here, so nothing gets left out or moved to another day.

Usage: python -m pipeline.events
"""
import datetime as dt
import html
import re
import urllib.request

URL = "https://www.skibanff.com/events/events/events-calendar"
DAYS = 14
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (compatible; ski-weather-dashboard/1.0)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", errors="replace")


def _text(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()


def _span(md, today):
    """(first day, last day). The calendar shows no year: take the span that is on today,
    else the nearest one."""
    spans = []
    for y in range(today.year - 1, today.year + 2):
        try:
            a = dt.date(y, MONTHS[md[0][0][:3].title()], int(md[0][1]))
            b = dt.date(y, MONTHS[md[-1][0][:3].title()], int(md[-1][1]))
            spans.append((a, b if b >= a else b.replace(year=y + 1)))
        except (KeyError, ValueError):      # 29 Feb in an ordinary year, or not a month
            continue
    return min(spans, key=lambda s: max((s[0] - today).days, (today - s[1]).days, 0), default=None)


def _clock(t):
    """'1:30pm - 4:30pm' -> '1:30–4:30 pm'"""
    ts = [(m[1], m[2], m[3].lower()) for m in re.finditer(r"(\d{1,2}):(\d{2})\s*([ap]m)", t, re.I)]
    if not ts:
        return t
    one = lambda h, m, ap, tail: "noon" if (h, m, ap) == ("12", "00", "pm") else (  # noqa: E731
        h + (f":{m}" if m != "00" else "") + (f" {ap}" if tail else ""))
    if len(ts) == 1:
        return one(*ts[0], True).capitalize()
    a, b = ts[:2]
    return (one(*a, a[2] != b[2]) + "–" + one(*b, True)).capitalize()


def parse(page, today):
    """[{date, end, title, time, about}] for events on any day from today to DAYS ahead."""
    last, out = today + dt.timedelta(days=DAYS), []
    for row in page.split('class="views-row"')[1:]:
        title = re.search(r"<h3[^>]*>(.*?)</h3>", row, re.S)
        md = re.findall(r'class="month[^"]*">\s*([A-Za-z]+)\s*</span>\s*<span class="day[^"]*">\s*(\d+)', row)
        if not title or not md:
            continue
        span = _span(md[:2], today)
        if not span:
            continue
        a, b = span
        if b < today or a > last:
            continue
        when = re.search(r'icon-clock"[^>]*>(.*?)</div>', row, re.S)
        about = re.search(r"<p(?:\s[^>]*)?>(.*?)</p>", row, re.S)
        e = {"date": a, "end": b, "title": _text(title[1]), "time": _clock(_text(when[1])) if when else "",
             "about": _text(about[1])[:300] if about else ""}
        if e not in out:
            out.append(e)
    out.sort(key=lambda e: (e["date"], e["title"]))
    joined = []       # the same event on back-to-back days is one line
    for e in out:
        p = next((x for x in joined if (x["title"], x["time"]) == (e["title"], e["time"])
                  and x["end"] + dt.timedelta(days=1) == e["date"]), None)
        if p:
            p["end"] = e["end"]
        else:
            joined.append(e)
    joined.sort(key=lambda e: (max(e["date"], today), e["date"]))
    return [{**e, "date": e["date"].isoformat(), "end": e["end"].isoformat()} for e in joined]


def upcoming(today):
    page = fetch()
    if 'class="views-row"' not in page:
        raise ValueError(f"no event rows on the page ({len(page)} bytes)")
    return parse(page, today)


if __name__ == "__main__":
    for x in upcoming(dt.date.today()):
        print(x)
