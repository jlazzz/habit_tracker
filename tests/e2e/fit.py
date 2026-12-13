"""Browser checks for the one-screen layout: no page scroll at common sizes, lists that scroll in their boxes, and the panels. Run with tests/e2e/run.sh"""
import datetime
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

BASE = sys.argv[1]
TZ = "America/Toronto"
NOW = datetime.datetime(2026, 10, 12, 2, 30, tzinfo=datetime.timezone.utc)
TODAY = datetime.date(2026, 10, 11)
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if not cond else ""))
    if not cond:
        failures.append(name)


def api(method, path, payload=None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read())


def day(back):
    return (TODAY - datetime.timedelta(days=back)).isoformat()


# A realistic amount of content: 6 habits, 4 people, 3 tasks, a rating and a note
habit_ids = []
for i, name in enumerate(["Read", "Run", "Meditate", "Stretch", "Practise piano", "No phone in bed"]):
    hid = api("POST", "/habits", {"name": name, "created": day(60), "area": ["learning", "body", "mind", "body", "learning", "mind"][i]})["id"]
    habit_ids.append(hid)
    for back in range(i % 2, 40, i + 1):
        api("PUT", f"/habits/{hid}/history/{day(back)}", {"done": True})
for i, name in enumerate(["Mum", "Sam", "Priya", "Old flatmates"]):
    t = api("POST", "/tasks", {"name": name, "kind": "person"})["id"]
    api("PATCH", f"/tasks/{t}", {"last_done": day(3 + 9 * i)})
for i, name in enumerate(["Water the plants", "Change the sheets", "Call the dentist"]):
    t = api("POST", "/tasks", {"name": name})["id"]
    if i < 2:
        api("PATCH", f"/tasks/{t}", {"last_done": day(2 + 5 * i)})
api("PUT", f"/days/{day(0)}", {"rating": 3, "note": "Long walk by the river, then cooked for everyone."})

for i, (title, kind) in enumerate((("Pottery class", "hobby"), ("Night market", "place"), ("Dal", "recipe"))):
    api("POST", "/tries", {"title": title, "kind": kind, "created": day(5)})
for back in range(1, 60):
    if back % 4:
        api("PUT", f"/days/{day(back)}", {"rating": back % 3 + 1})
for back, note in ((2, "Argument at work, went to bed early."), (9, "Best day in weeks."), (12, "Rain all day.")):
    api("PUT", f"/days/{day(back)}", {"note": note})

with sync_playwright() as p:
    browser = p.chromium.launch()
    errors = []

    def open_page(width, height, scheme="light", touch=False):
        context = browser.new_context(timezone_id=TZ, locale="en-US", viewport={"width": width, "height": height}, color_scheme=scheme, has_touch=touch)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.clock.install(time=NOW)
        page.goto(BASE)
        page.wait_for_selector("#people-list .task")
        page.wait_for_selector("#try-list .task")
        page.wait_for_selector("#rating button[aria-checked=true]")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        return context, page

    def metrics(page):
        return page.evaluate("""() => {
            const sheet = document.getElementById('sheet');
            const seen = e => e.getClientRects().length > 0;
            const over = [...sheet.querySelectorAll('*')].filter(e => seen(e) && !e.closest('svg')).filter(e => {
                const r = e.getBoundingClientRect();
                return r.right > innerWidth + 1 || r.left < -1;
            }).map(e => e.tagName + '.' + e.className + '#' + e.id).slice(0, 4);
            const sizes = [...sheet.querySelectorAll('.habit .name')].filter(seen).map(n => parseFloat(getComputedStyle(n).fontSize));
            const listSizes = [...sheet.querySelectorAll('.task .name')].filter(seen).map(n => parseFloat(getComputedStyle(n).fontSize));
            const ticks = [...sheet.querySelectorAll('.tick')].filter(seen).map(n => n.getBoundingClientRect().height);
            // Things that should never overlap: the sections themselves
            const boxes = [...sheet.querySelectorAll('.dayhead, .band, .record-line')].filter(seen).map(e => [e.className, e.getBoundingClientRect()]);
            const hits = [];
            boxes.forEach(([a, r], i) => boxes.slice(i + 1).forEach(([b, q]) => {
                if (r.left < q.right - 1 && q.left < r.right - 1 && r.top < q.bottom - 1 && q.top < r.bottom - 1) hits.push(a + ' / ' + b);
            }));
            // Text cut off or running over its neighbour
            const spill = [...sheet.querySelectorAll('.stats > *, .label, .rating button, .section-head, .dayhead h1')].filter(seen)
                .filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline').map(e => e.className + '#' + e.id + ':' + e.textContent.trim().slice(0, 20)).slice(0, 5);
            // A list that scrolls has rows below its box
            const cut = [...sheet.querySelectorAll('.scroll')].filter(l => l.scrollHeight > l.clientHeight + 1).map(l => l.id);
            return {
                overflowY: document.documentElement.scrollHeight - innerHeight,
                overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                over, hits, spill, cut, minName: Math.min(...sizes), minList: Math.min(...listSizes), minTick: Math.min(...ticks),
            };
        }""")

    # ---------- everything on one screen, without scrolling ----------
    sizes = ((2560, 1300), (1920, 1080), (1920, 940), (1536, 730), (1440, 900), (1440, 760), (1366, 768), (1366, 650), (1280, 800), (1280, 720), (1280, 600), (1024, 768), (960, 940), (800, 1180))
    for width, height in sizes:
        context, page = open_page(width, height)
        for period in ("30D", "7D", "90D", "1Y", "All"):
            page.click(f"#periods >> text={period}")
            m = metrics(page)
            check(f"{width}x{height} {period}: no vertical scroll", m["overflowY"] <= 0, str(m))
            check(f"{width}x{height} {period}: no sideways scroll, nothing off the edge", m["overflowX"] <= 0 and m["over"] == [], str(m))
            check(f"{width}x{height} {period}: sections don't overlap, text isn't cut", m["hits"] == [] and m["spill"] == [], str(m))
            check(f"{width}x{height} {period}: readable and tappable", m["minName"] >= 18 and m["minList"] >= 15 and m["minTick"] >= 34, str(m))
            if period == "30D":
                print(f"     {width}x{height}: lists that scroll: {m['cut']}")
                page.screenshot(path=f"/shots/fit-{width}x{height}.png")
            if width == 1440 and height == 900:
                page.screenshot(path=f"/shots/period-{period}.png")
        if height >= 720:
            check(f"{width}x{height}: every habit and every row of the short lists is in full view", m["cut"] in ([], ["people-list"]), str(m))
        if (width, height) == (1440, 900):
            page.click("#theme-toggle")
            page.click("#periods >> text=30D")
            page.wait_for_timeout(300)
            page.screenshot(path="/shots/fit-1440x900-dark.png")
        context.close()
    context, page = open_page(1280, 800, touch=True)
    m = metrics(page)
    page.screenshot(path="/shots/fit-touch.png")
    check("touch laptop: no scroll", m["overflowY"] <= 0 and m["overflowX"] <= 0, str(m))
    small = page.evaluate("""() => [...document.querySelectorAll('#sheet button, #sheet .tick')].filter(e => {
        const r = e.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && !e.disabled && r.height < 34;
    }).map(e => (e.id || e.className || e.textContent.trim()) + ':' + Math.round(e.getBoundingClientRect().height)).slice(0, 8)""")
    check("touch laptop: buttons are big enough for a finger", small == [], str(small))
    context.close()

    # ---------- too much for the screen: the boxes scroll, the page doesn't ----------
    extra = [api("POST", "/habits", {"name": f"Extra habit number {i}", "created": day(5)})["id"] for i in range(19)]
    people = [api("POST", "/tasks", {"name": f"Friend {i}", "kind": "person"})["id"] for i in range(10)]
    context, page = open_page(1366, 650)
    m = metrics(page)
    check("25 habits and 14 people: still no page scroll", m["overflowY"] <= 0 and m["overflowX"] <= 0, str(m))
    check("the habits and the long list scroll inside their boxes; the short lists keep every row", sorted(m["cut"]) == ["habit-list", "people-list"], str(m))
    fades = page.evaluate("[...document.querySelectorAll('.scroll.more-below')].map(l => l.id)")
    check("a box with more below fades out at the bottom", sorted(fades) == ["habit-list", "people-list"], str(fades))
    page.screenshot(path="/shots/fit-crowded.png")
    page.locator("#habit-list .tick").last.scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    check("scrolled to the bottom, the fade goes", "more-below" not in page.get_attribute("#habit-list", "class"))
    page.locator("#habit-list .tick").last.click()
    page.wait_for_timeout(300)
    check("and the last habit can be ticked", api("GET", "/habits")[-1]["done"] == [day(0)])
    check("the day heading stays put while the habits scroll", page.locator(".ledger-head").bounding_box()["y"] < page.locator("#habit-list").bounding_box()["y"])
    page.screenshot(path="/shots/fit-crowded-scrolled.png")
    context.close()
    for hid in extra:
        api("DELETE", f"/habits/{hid}")
    for tid in people:
        api("DELETE", f"/tasks/{tid}")

    # ---------- what can be changed looks different from what is a record ----------
    context, page = open_page(1440, 900)
    border = lambda sel: page.eval_on_selector(sel, "e => getComputedStyle(e).borderTopWidth")
    for sel in (".tick", "#rating", "#day-note", "#people-list .box-button", "#try-list .box-button"):
        check(f"outlined: {sel}", border(sel) != "0px", border(sel))
    for sel in (".cell-box", ".record-line", ".section-head"):
        check(f"flat: {sel}", border(sel) == "0px", border(sel))
    ground = lambda sel: page.eval_on_selector(sel, "e => getComputedStyle(e).backgroundColor")
    band = ground("#ledger")
    check("the sections share one shade, the record line stays plain", band == "rgb(235, 228, 214)"
          and all(ground(sel) == band for sel in (".day", "[data-edit=people]", "[data-edit=tasks]", "[data-edit=try]"))
          and ground("#record") == "rgba(0, 0, 0, 0)", band)
    check("there is a clear gap between shaded sections", min(page.evaluate("""(() => {
        const r = q => document.querySelector(q).getBoundingClientRect();
        return [r('.day').top - r('#ledger').bottom, r('[data-edit=tasks]').top - r('[data-edit=people]').bottom, r('.side-col').left - r('#ledger').right];
    })()""")) >= 8)
    check("each list has its pencil beside its heading", page.locator(".band .section-head .pen-button").count() == 4)
    check("no add boxes on the sheet", page.locator("#sheet form.add").count() == 0)
    check("the date lines up with the headings in the boxes", abs(page.locator("#day-title").bounding_box()["x"] - page.locator("#ledger h2").bounding_box()["x"]) <= 2)
    context.close()

    # ---------- panels ----------
    context, page = open_page(1440, 900)

    def open_panel(name):
        if name in ("notes", "record"):
            page.click("#open-record")
            if name == "notes":
                page.click("#open-notes")
            return
        if not page.locator(f"[data-edit={name}].editing").count():
            page.click(f"[data-edit={name}] .pen-button")
        page.click(f"[data-edit={name}] >> text=More")

    for name in ("habits", "people", "tasks", "try", "notes", "record"):
        open_panel(name)
        check(f"{name} panel opens", page.is_visible(f"#panel-{name}"))
        wide = page.evaluate("n => { const d = document.getElementById('panel-' + n); return d.scrollWidth - d.clientWidth; }", name)
        check(f"{name} panel doesn't scroll sideways", wide <= 0, str(wide))
        page.screenshot(path=f"/shots/panel-{name}.png")
        page.keyboard.press("Escape")
        check(f"{name} panel closes with Escape", not page.is_visible(f"#panel-{name}"))
    open_panel("habits")
    page.mouse.click(200, 400)
    check("pressing outside closes it", not page.is_visible("#panel-habits"))
    open_panel("habits")
    page.fill("#habit-input-2", "Read")
    page.locator("#habit-form-2 button").click()
    page.wait_for_selector("#panel-habits #error:not([hidden])")
    check("errors show inside an open panel", page.is_visible("#error"))
    page.locator("#panel-habits .panel-close").click()
    # the dialog's close event comes a moment after the press
    page.wait_for_function("document.querySelector('.page #error') !== null", timeout=3000)
    check("and clear when it closes", not page.is_visible("#error") and page.locator(".page #error").count() == 1)
    context.close()
    errors = [e for e in errors if "409" not in e]

    # ---------- a brand new, empty tracker ----------
    for h in api("GET", "/habits"):
        api("DELETE", f"/habits/{h['id']}")
    for t in api("GET", "/tasks"):
        api("DELETE", f"/tasks/{t['id']}")
    for t in api("GET", "/tries"):
        api("DELETE", f"/tries/{t['id']}")
    context = browser.new_context(timezone_id=TZ, locale="en-US", viewport={"width": 1366, "height": 650})
    page = context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_timeout(500)
    check("empty: fits", page.evaluate("document.documentElement.scrollHeight - innerHeight") <= 0)
    check("empty: says what to do", "first habit" in page.inner_text("#habit-list") and "pencil" in page.inner_text("#people-list"))
    page.screenshot(path="/shots/empty.png")
    context.close()

    check("no page errors", errors == [], str(errors))
    browser.close()

print(f"\n{len(failures)} failed: {failures}" if failures else "\nall passed")
sys.exit(1 if failures else 0)
