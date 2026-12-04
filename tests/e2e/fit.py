"""Browser checks for the wide Today layout and for reordering sections. Run with tests/e2e/run.sh"""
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
            const sizes = [...sheet.querySelectorAll('.name')].filter(seen).map(n => parseFloat(getComputedStyle(n).fontSize));
            const ticks = [...sheet.querySelectorAll('.tick')].filter(seen).map(n => n.getBoundingClientRect().height);
            // Things that should never overlap: the sections themselves
            const boxes = [...sheet.querySelectorAll('.dayhead, .ledger, .block')].filter(seen).map(e => [e.className + (e.dataset.section || ''), e.getBoundingClientRect()]);
            const hits = [];
            boxes.forEach(([a, r], i) => boxes.slice(i + 1).forEach(([b, q]) => {
                if (r.left < q.right - 1 && q.left < r.right - 1 && r.top < q.bottom - 1 && q.top < r.bottom - 1) hits.push(a + ' / ' + b);
            }));
            // Text cut off or running over its neighbour inside rows
            const spill = [...sheet.querySelectorAll('.stats > *, .legend, .label, .rating button, .section-head, .key')].filter(seen)
                .filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline').map(e => e.className + '#' + e.id + ':' + e.textContent.trim().slice(0, 20)).slice(0, 5);
            return {
                overflowY: document.documentElement.scrollHeight - innerHeight,
                overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                scale: Number(Number(getComputedStyle(sheet).getPropertyValue('--s')).toFixed(2)),
                folded: sheet.classList.contains('folded'),
                more: [...sheet.querySelectorAll('.more')].filter(seen).map(b => b.textContent),
                habits: [...document.querySelectorAll('#habit-list > li')].filter(seen).length,
                over, hits, spill, minName: Math.min(...sizes), minTick: Math.min(...ticks),
            };
        }""")

    # ---------- everything on one screen, without scrolling ----------
    sizes = ((2560, 1300), (1920, 1080), (1920, 940), (1536, 730), (1440, 900), (1440, 760), (1366, 768), (1366, 650), (1280, 720), (1280, 600), (1024, 768), (960, 940), (800, 1180))
    for width, height in sizes:
        context, page = open_page(width, height)
        for period in ("30D", "7D", "90D", "1Y", "All"):
            page.click(f"#periods >> text={period}")
            m = metrics(page)
            check(f"{width}x{height} {period}: no vertical scroll", m["overflowY"] <= 0, str(m))
            check(f"{width}x{height} {period}: no sideways scroll, nothing off the edge", m["overflowX"] <= 0 and m["over"] == [], str(m))
            check(f"{width}x{height} {period}: sections don't overlap, text isn't cut", m["hits"] == [] and m["spill"] == [], str(m))
            check(f"{width}x{height} {period}: readable and tappable", m["minName"] >= 16 and m["minTick"] >= 24, str(m))
            if period == "30D":
                print(f"     {width}x{height}: scale {m['scale']}, folded {m['folded']}, {m['more']}, {-m['overflowY']}px to spare")
                page.screenshot(path=f"/shots/fit-{width}x{height}.png")
            if width == 1440 and height == 900:
                page.screenshot(path=f"/shots/period-{period}.png")
        if (width, height) == (1440, 900):
            page.click("#theme-toggle")
            page.click("#periods >> text=30D")
            page.wait_for_timeout(300)
            page.screenshot(path="/shots/fit-1440x900-dark.png")
        check(f"{width}x{height}: every habit is on screen", m["habits"] == 6, str(m))
        context.close()
    context, page = open_page(1024, 768, touch=True)
    m = metrics(page)
    page.screenshot(path="/shots/fit-touch.png")
    print("     touch tablet", m["scale"], m["more"], m["overflowY"])
    check("touch tablet: no scroll", m["overflowY"] <= 0 and m["overflowX"] <= 0, str(m))
    context.close()

    # ---------- the size follows the window ----------
    context, page = open_page(1920, 1080)
    big = metrics(page)["scale"]
    page.set_viewport_size({"width": 1366, "height": 650})
    page.wait_for_timeout(500)
    small = metrics(page)
    check("a smaller window shrinks everything and still fits", small["scale"] < big and small["overflowY"] <= 0, f"{big} {small}")
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.wait_for_timeout(500)
    check("growing it again restores the size", metrics(page)["scale"] == big, str(metrics(page)))
    page.screenshot(path="/shots/fit-big.png")
    context.close()

    # ---------- too much for the screen: lists shorten, nothing is lost ----------
    extra = [api("POST", "/habits", {"name": f"Extra habit number {i}", "created": day(5)})["id"] for i in range(19)]
    people = [api("POST", "/tasks", {"name": f"Friend {i}", "kind": "person"})["id"] for i in range(10)]
    context, page = open_page(1366, 650)
    m = metrics(page)
    check("25 habits: still no scroll", m["overflowY"] <= 0 and m["overflowX"] <= 0, str(m))
    check("the cut lists say how many are left out", any("more habits" in t for t in m["more"]) and m["habits"] + int(page.inner_text("#habits-more").split()[1]) == 25, str(m))
    check("the record is folded away but says so", m["folded"] and page.get_attribute("#record-toggle", "aria-expanded") == "false")
    page.screenshot(path="/shots/fit-crowded.png")
    page.click("#habits-more")
    check("Show more brings every habit", metrics(page)["habits"] == 25 and page.locator("#habit-list .tick").last.is_visible())
    page.screenshot(path="/shots/fit-all-habits.png", full_page=True)
    page.locator("#habit-list .tick").last.click()
    page.wait_for_timeout(300)
    check("and they can be ticked", api("GET", "/habits")[-1]["done"] == [day(0)])
    page.click("#habits-more")
    check("Show fewer puts the sections back", page.is_visible("#today-blocks") and metrics(page)["overflowY"] <= 0)
    page.click("[data-more=people-list]")
    check("N more opens the whole list", page.locator("#people-edit > li").count() == 14 and page.is_visible("#panel-people"))
    page.keyboard.press("Escape")
    page.click("#record-toggle")
    check("a record folded for want of room opens as a panel", page.is_visible("#panel-record"))
    page.keyboard.press("Escape")
    context.close()
    for hid in extra:
        api("DELETE", f"/habits/{hid}")
    for tid in people:
        api("DELETE", f"/tasks/{tid}")

    # ---------- folding the record by hand ----------
    context, page = open_page(1440, 900)
    before = metrics(page)["scale"]
    page.click("#record-toggle")
    m = metrics(page)
    check("the record folds and the rest grows into the room", m["folded"] and m["scale"] > before and not page.is_visible("#record-blocks"), str(m))
    page.reload()
    page.wait_for_selector("#people-list .task")
    check("folding is remembered", not page.is_visible("#record-blocks"))
    page.click("#record-toggle")
    check("and it opens again", page.is_visible("#record-blocks") and not metrics(page)["folded"])

    # ---------- what can be changed looks different from what is a record ----------
    border = lambda sel: page.eval_on_selector(sel, "e => getComputedStyle(e).borderTopWidth")
    for sel in (".tick", "#rating", "#day-note", "#habit-input", "#people-list .box-button", "#try-list .box-button"):
        check(f"outlined: {sel}", border(sel) != "0px", border(sel))
    for sel in (".cell-box", ".figure", ".weekday .track", "#recent-notes .note"):
        check(f"flat: {sel}", border(sel) == "0px", border(sel))
    check("record headings are quiet, the others blue", page.eval_on_selector("#record-blocks h2", "e => getComputedStyle(e).color") != page.eval_on_selector("#today-blocks h2", "e => getComputedStyle(e).color"))
    check("every Edit button carries the pencil", page.locator(".edit-open").count() == page.locator(".edit-open .pen").count() == 4)
    check("the key explains it", "outlined" in page.inner_text(".key").lower() and "record" in page.inner_text(".key").lower())

    # ---------- arranging ----------
    order = lambda box: page.evaluate("id => [...document.getElementById(id).children].map(b => b.dataset.section)", box)
    check("default order", order("today-blocks") == ["day", "people", "tasks", "try"] and order("record-blocks") == ["figures", "weekday", "area", "notes"])
    check("move buttons hidden until Arrange", not page.locator(".moves").first.is_visible())
    page.click("#arrange")
    block = lambda name: page.locator(f".blocks .block[data-section={name}]")
    check("first can't go up, last can't go down", block("day").locator("[data-move='-1']").is_disabled() and block("try").locator("[data-move='1']").is_disabled())
    check("labelled for screen readers", block("people").locator("[data-move='-1']").get_attribute("aria-label") == "Move the People section up")
    block("try").locator("[data-move='-1']").click()
    block("notes").locator("[data-move='-1']").click()
    m = metrics(page)
    check("arranging still fits", m["overflowY"] <= 0 and m["overflowX"] <= 0 and m["over"] == [], str(m))
    page.screenshot(path="/shots/fit-arranging.png")
    page.click("#arrange")
    page.reload()
    page.wait_for_selector("#people-list .task")
    check("the order is kept", order("today-blocks") == ["day", "people", "try", "tasks"] and order("record-blocks") == ["figures", "weekday", "notes", "area"])
    context.close()

    # ---------- panels ----------
    context, page = open_page(1440, 900)
    for name, button in (("habits", "#edit-habits"), ("people", "#edit-people"), ("tasks", "#edit-tasks"), ("try", "#edit-try"), ("notes", "#open-notes"), ("record", "#open-record")):
        page.click(button)
        check(f"{name} panel opens", page.is_visible(f"#panel-{name}"))
        wide = page.evaluate("n => { const d = document.getElementById('panel-' + n); return d.scrollWidth - d.clientWidth; }", name)
        check(f"{name} panel doesn't scroll sideways", wide <= 0, str(wide))
        page.screenshot(path=f"/shots/panel-{name}.png")
        page.keyboard.press("Escape")
        check(f"{name} panel closes with Escape", not page.is_visible(f"#panel-{name}"))
    page.click("#edit-habits")
    page.mouse.click(200, 400)
    check("pressing outside closes it", not page.is_visible("#panel-habits"))
    page.click("#edit-habits")
    page.fill("#habit-input-2", "Read")
    page.locator("#habit-form-2 button").click()
    page.wait_for_selector("#panel-habits #error:not([hidden])")
    check("errors show inside an open panel", page.is_visible("#error"))
    page.locator("#panel-habits .panel-close").click()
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
    check("empty: says what to do", "first habit" in page.inner_text("#habit-list"))
    page.screenshot(path="/shots/empty.png")
    context.close()

    check("no page errors", errors == [], str(errors))
    browser.close()

print(f"\n{len(failures)} failed: {failures}" if failures else "\nall passed")
sys.exit(1 if failures else 0)
