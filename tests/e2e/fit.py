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

with sync_playwright() as p:
    browser = p.chromium.launch()
    errors = []

    def open_page(width, height, scheme="light"):
        context = browser.new_context(timezone_id=TZ, locale="en-US", viewport={"width": width, "height": height}, color_scheme=scheme)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.clock.install(time=NOW)
        page.goto(BASE)
        page.wait_for_selector("#habit-list label")
        page.wait_for_selector("#people-list .task")
        page.wait_for_selector("#rating button[aria-checked=true]")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        return context, page

    def metrics(page):
        return page.evaluate("""() => ({
            overflowY: document.documentElement.scrollHeight - window.innerHeight,
            overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            fit: [...document.getElementById('view-today').classList].filter(c => c.startsWith('fit-')),
            columns: new Set([...document.querySelectorAll('#today-blocks .block')].map(b => Math.round(b.getBoundingClientRect().left))).size,
            headLeft: document.querySelector('.today-head').getBoundingClientRect().right <= document.querySelector('#today-blocks').getBoundingClientRect().left,
            hidden: [...document.querySelectorAll('#today-blocks .block')].filter(b => b.getBoundingClientRect().bottom > window.innerHeight + 1).map(b => b.dataset.section),
        })""")

    # ---------- fits without scrolling on ordinary desktop and laptop screens ----------
    for width, height in ((1920, 1080), (1920, 940), (1536, 730), (1440, 900), (1440, 760), (1366, 768), (1366, 650), (1280, 720)):
        context, page = open_page(width, height)
        m = metrics(page)
        check(f"{width}x{height}: Today fits with no vertical scroll", m["overflowY"] <= 0 and m["hidden"] == [], str(m))
        check(f"{width}x{height}: no sideways scroll", m["overflowX"] <= 0, str(m))
        check(f"{width}x{height}: date column beside at least two section columns", m["headLeft"] and m["columns"] >= 2, str(m))
        ticks = page.evaluate("[...document.querySelectorAll('#today-blocks .tick')].map(t => t.getBoundingClientRect().height)")
        check(f"{width}x{height}: ticks stay a comfortable size", min(ticks) >= 30, str(ticks))
        names = page.evaluate("[...document.querySelectorAll('#today-blocks .name')].map(n => parseFloat(getComputedStyle(n).fontSize))")
        check(f"{width}x{height}: names stay readable", min(names) >= 18, str(min(names)))
        print(f"     {width}x{height}: density {m['fit'] or 'full'}, {m['columns']} columns, {-m['overflowY']}px to spare")
        page.screenshot(path=f"/shots/fit-{width}x{height}.png")
        if (width, height) == (1440, 900):
            first = page.locator("#habit-list label.habit").nth(2)
            was = first.locator("input").is_checked()
            first.locator(".tick").click()
            page.wait_for_timeout(250)
            check("ticking works in the wide layout", first.locator("input").is_checked() != was)
            first.locator(".tick").click()
            page.wait_for_timeout(250)
            page.click("#theme-toggle")
            page.wait_for_timeout(300)
            page.screenshot(path="/shots/fit-1440x900-dark.png")
        context.close()

    # density only steps down when it has to
    context, page = open_page(1920, 1080)
    check("a big screen keeps full density", metrics(page)["fit"] == [], str(metrics(page)))
    page.set_viewport_size({"width": 1366, "height": 650})
    page.wait_for_timeout(400)
    small = metrics(page)
    check("shrinking the window steps density down and still fits", small["fit"] != [] and small["overflowY"] <= 0, str(small))
    page.set_viewport_size({"width": 1920, "height": 1080})
    page.wait_for_timeout(400)
    check("growing it again restores full density", metrics(page)["fit"] == [], str(metrics(page)))
    # narrower than the wide layout (1250px and up): the classic single column, which scrolls
    page.set_viewport_size({"width": 1000, "height": 800})
    page.wait_for_timeout(400)
    m = metrics(page)
    check("below 1250px it is one column with no density classes", m["columns"] == 1 and m["fit"] == [] and m["overflowX"] <= 0, str(m))
    context.close()

    # far more content than any screen holds: no breakage, it simply scrolls
    extra = [api("POST", "/habits", {"name": f"Extra habit number {i}", "created": day(5)})["id"] for i in range(14)]
    context, page = open_page(1366, 650)
    m = metrics(page)
    check("too much content: densest step, scrolls down, never sideways", m["fit"] == ["fit-1", "fit-2"] and m["overflowY"] > 0 and m["overflowX"] <= 0, str(m))
    check("too much content: add boxes return in edit mode", not page.is_visible("#habit-input"))
    page.click("#edit-habits")
    check("edit mode shows the add box again", page.is_visible("#habit-input"))
    page.click("#edit-habits")
    context.close()
    for hid in extra:
        api("DELETE", f"/habits/{hid}")

    # ---------- reordering sections on Today ----------
    context, page = open_page(1440, 900)
    order = lambda: page.evaluate("[...document.querySelectorAll('#today-blocks .block')].map(b => b.dataset.section)")
    check("default section order", order() == ["habits", "day", "people", "tasks"], str(order()))
    check("section move buttons hidden until editing", not page.locator("#today-blocks .moves").first.is_visible())
    page.click("#edit-people")
    block = lambda name: page.locator(f"#today-blocks .block[data-section={name}]")
    check("first section can't go up, last can't go down", block("habits").locator("[data-move='-1']").is_disabled() and block("tasks").locator("[data-move='1']").is_disabled()
          and not block("habits").locator("[data-move='1']").is_disabled())
    check("move buttons are labelled for screen readers", block("people").locator("[data-move='-1']").get_attribute("aria-label") == "Move the People section up")
    block("people").locator("[data-move='-1']").click()
    check("People moves up one", order() == ["habits", "people", "day", "tasks"], str(order()))
    block("people").locator("[data-move='-1']").click()
    check("and to the top", order() == ["people", "habits", "day", "tasks"] and block("people").locator("[data-move='-1']").is_disabled(), str(order()))
    block("day").locator("[data-move='1']").click()
    check("The day moves down", order() == ["people", "habits", "tasks", "day"], str(order()))
    page.click("#edit-people")
    m = metrics(page)
    check("reordered page still fits", m["overflowY"] <= 0 and m["overflowX"] <= 0, str(m))
    lefts = page.evaluate("[...document.querySelectorAll('#today-blocks .block')].map(b => [b.dataset.section, Math.round(b.getBoundingClientRect().left), Math.round(b.getBoundingClientRect().top)])")
    check("columns fill in the chosen order", lefts[0][0] == "people" and lefts[0][1] == min(l[1] for l in lefts) and lefts[0][2] == min(l[2] for l in lefts), str(lefts))
    page.screenshot(path="/shots/fit-reordered.png")
    # everything still works after moving
    page.locator("#people-list .task").first.locator("button").click()
    page.wait_for_function("[...document.querySelectorAll('#people-list .since b')].some(b => b.innerText === 'Today')")
    check("moved sections keep working", True)
    page.reload()
    page.wait_for_selector("#habit-list label")
    check("order survives a reload", order() == ["people", "habits", "tasks", "day"], str(order()))

    # ---------- reordering sections on Record ----------
    page.click(".masthead a[data-view=record]")
    page.wait_for_selector("#entries .entry")
    rorder = lambda: page.evaluate("[...document.querySelectorAll('#record-blocks .block')].map(b => b.dataset.section)")
    default = ["ratings", "chart", "weekday", "area", "habits", "new", "tasks", "people"]
    check("default record order", rorder() == default, str(rorder()))
    check("record move buttons hidden until arranging", not page.locator("#record-blocks .moves").first.is_visible())
    page.click("#edit-record")
    check("Arrange sections shows them", page.locator("#record-blocks .moves").first.is_visible() and page.inner_text("#edit-record").lower() == "done editing")
    rblock = lambda name: page.locator(f"#record-blocks .block[data-section={name}]")
    for _ in range(4):
        rblock("habits").locator("[data-move='-1']").click()
    rblock("ratings").locator("[data-move='1']").click()
    expected = ["habits", "chart", "ratings", "weekday", "area", "new", "tasks", "people"]
    check("record sections move", rorder() == expected, str(rorder()))
    tops = page.evaluate("[...document.querySelectorAll('#record-blocks .block')].map(b => b.getBoundingClientRect().top)")
    check("they are laid out in that order", tops == sorted(tops))
    page.click("#edit-record")
    check("charts still drawn after moving", page.locator("#chart .bar").count() > 0 and page.locator("#entries .entry").count() == 6 and page.locator("#sorts button").count() == 5)
    page.click("#sorts >> text=Name")
    names = [n.inner_text() for n in page.locator("#entries .entry .name").all()]
    check("controls inside a moved section still work", names == sorted(names), str(names))
    page.screenshot(path="/shots/record-reordered.png", full_page=True)
    page.reload()
    page.wait_for_selector("#entries .entry")
    check("record order survives a reload, today's is separate", rorder() == expected and order() == ["people", "habits", "tasks", "day"], str(rorder()))
    context.close()

    # ---------- phone ----------
    context = browser.new_context(timezone_id=TZ, locale="en-US", viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page = context.new_page()
    page.goto(BASE)
    page.wait_for_selector("#habit-list label")
    page.locator("#edit-habits").tap()
    sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    check("phone: section move buttons fit", sw <= cw and page.locator("#today-blocks .moves").first.is_visible(), f"{sw} > {cw}")
    small = page.evaluate("[...document.querySelectorAll('.moves button')].filter(b => b.getBoundingClientRect().height > 0 && b.getBoundingClientRect().height < 40).length")
    check("phone: move buttons are big enough to tap", small == 0, str(small))
    page.locator("#today-blocks .block[data-section=tasks] [data-move='-1']").tap()
    check("phone: sections move by touch", page.evaluate("[...document.querySelectorAll('#today-blocks .block')].map(b => b.dataset.section)") == ["habits", "day", "tasks", "people"])
    page.screenshot(path="/shots/phone-sections-editing.png", full_page=True)
    context.close()

    check("no page errors", errors == [], str(errors))
    browser.close()

print(f"\n{len(failures)} failed: {failures}" if failures else "\nall passed")
sys.exit(1 if failures else 0)
