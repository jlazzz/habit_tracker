"""Browser checks for day ratings/notes, task undo, editing lists in place and the Full record. Run with tests/e2e/run.sh"""
import datetime
import json
import sys
import urllib.request

from playwright.sync_api import sync_playwright

BASE = sys.argv[1]
TZ = "America/Toronto"
NOW = datetime.datetime(2026, 10, 12, 2, 30, tzinfo=datetime.timezone.utc)  # 22:30 local, Sun Oct 11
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


def days():
    return {d["date"]: d for d in api("GET", "/days")}


with sync_playwright() as p:
    browser = p.chromium.launch()
    for name in ("Read", "Run", "Stretch"):
        api("POST", "/habits", {"name": name, "created": day(40)})
    task = api("POST", "/tasks", {"name": "Water mom's plants"})["id"]
    api("PATCH", f"/tasks/{task}", {"last_done": day(9)})
    api("PATCH", f"/tasks/{task}", {"last_done": day(2)})

    context = browser.new_context(timezone_id=TZ, locale="en-US", viewport={"width": 1400, "height": 1400})
    page = context.new_page()
    errors, alerts = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "409" not in m.text else None)
    page.on("dialog", lambda d: (alerts.append(d.message), d.dismiss()))
    page.clock.install(time=NOW)
    page.goto(BASE)
    page.wait_for_selector("#habit-list .habit")
    page.wait_for_selector("#rating button")

    def settle():
        page.clock.run_for(900)
        page.wait_for_timeout(150)

    # ---------- rating ----------
    buttons = page.locator("#rating button")
    check("three rating choices", [b.inner_text().strip().lower() for b in buttons.all()] == ["bad", "okay", "good"])
    check("nothing chosen at first", [b.get_attribute("aria-checked") for b in buttons.all()] == ["false"] * 3)
    buttons.nth(2).click()
    page.wait_for_selector("#rating button[aria-checked=true]")
    check("choosing Good saves 3 for the local date", days() == {day(0): {"date": day(0), "rating": 3, "note": ""}}, str(days()))
    check("Good shows as chosen", [b.get_attribute("aria-checked") for b in buttons.all()] == ["false", "false", "true"])
    buttons.nth(2).click()
    page.wait_for_function("!document.querySelector('#rating button[aria-checked=true]')")
    check("pressing it again clears the rating", days() == {})
    buttons.nth(0).click()
    page.wait_for_selector("#rating button[aria-checked=true]")
    buttons.nth(1).click()
    page.wait_for_function("document.querySelectorAll('#rating button')[1].getAttribute('aria-checked') === 'true'")
    check("changing rating replaces it", days()[day(0)]["rating"] == 2)
    colors = [page.evaluate("i => getComputedStyle(document.querySelectorAll('#rating .mark i')[i]).backgroundColor", i) for i in range(3)]
    heights = [page.evaluate("i => document.querySelectorAll('#rating .mark i')[i].getBoundingClientRect().height", i) for i in range(3)]
    check("marks are red, yellow, green", colors == ["rgb(165, 46, 24)", "rgb(210, 160, 32)", "rgb(46, 156, 134)"], str(colors))
    check("marks also differ by height (bad < okay < good)", heights[0] < heights[1] < heights[2], str(heights))

    # ---------- note ----------
    note = page.locator("#day-note")
    h0 = note.bounding_box()["height"]
    note.click()
    page.keyboard.type("Slept badly. <b>it's</b> \"fine\"")
    check("status says saving while typing", page.inner_text("#note-status").lower().startswith("saving"), page.inner_text("#note-status"))
    check("not saved on every keystroke", days()[day(0)]["note"] == "")
    settle()
    check("saved shortly after typing stops", days()[day(0)] == {"date": day(0), "rating": 2, "note": "Slept badly. <b>it's</b> \"fine\""}, str(days()))
    check("status says saved", page.inner_text("#note-status").lower() == "saved", page.inner_text("#note-status"))
    page.keyboard.press("Enter")
    page.keyboard.type("Second line\nThird line\nFourth line")
    check("on one screen the box keeps its size", abs(note.bounding_box()["height"] - h0) < 2, f"{h0} -> {note.bounding_box()['height']}")
    check("typing isn't interrupted by saves", note.input_value().endswith("Fourth line"))

    # leaving the day straight after typing still saves, under the right date
    page.click("#day-prev")
    page.wait_for_function("document.getElementById('day-label').innerText.toLowerCase() === 'yesterday'")
    check("half-typed note saved when leaving the day", days()[day(0)]["note"].endswith("Fourth line"), str(days()[day(0)]))
    check("yesterday starts blank", note.input_value() == "" and page.locator("#rating button[aria-checked=true]").count() == 0)
    note.click()
    page.keyboard.type("Yesterday was better")
    page.click("#day-today")
    page.wait_for_function("document.getElementById('day-label').innerText === ''")
    d = days()
    check("note typed on yesterday is stored on yesterday", d[day(1)] == {"date": day(1), "rating": None, "note": "Yesterday was better"} and d[day(0)]["note"].startswith("Slept badly"), str(d))
    check("today's note is back in the box", note.input_value().startswith("Slept badly") and note.input_value().endswith("Fourth line"))
    page.reload()
    page.wait_for_selector("#rating button[aria-checked=true]")
    page.wait_for_function("document.getElementById('day-note').value.length > 0")
    check("rating and note survive a reload", page.locator("#rating button[aria-checked=true]").inner_text().strip().lower() == "okay" and note.input_value().startswith("Slept badly"))
    note.click()
    page.keyboard.press("Control+a")
    page.keyboard.press("Delete")
    note.blur()
    page.wait_for_timeout(200)
    check("clearing the note keeps the rating", days()[day(0)] == {"date": day(0), "rating": 2, "note": ""}, str(days().get(day(0))))

    # ---------- task undo ----------
    row = page.locator("#task-list .task").first
    check("task starts 2 days ago", row.locator(".since b").inner_text() == "2" and row.locator("button").inner_text().lower() == "done")
    row.locator("button").click()
    page.wait_for_function("document.querySelector('#task-list .since b').innerText === 'Today'")
    check("after Done today the button is Undo", row.locator("button").inner_text().lower() == "undo")
    t = api("GET", "/tasks")[0]
    check("done today logged", t["last_done"] == day(0) and t["log"] == [day(9), day(2), day(0)], str(t))
    page.reload()
    page.wait_for_selector("#task-list .task")
    check("Undo is still offered after a reload", row.locator("button").inner_text().lower() == "undo")
    row.locator("button").click()
    page.wait_for_function("document.querySelector('#task-list .since b').innerText === '2'")
    t = api("GET", "/tasks")[0]
    check("undo restores the previous date and log", t["last_done"] == day(2) and t["log"] == [day(9), day(2)], str(t))
    check("button is Done today again", row.locator("button").inner_text().lower() == "done")

    # ---------- reorder, in place ----------
    def order():
        return [n.inner_text() for n in page.locator("#habit-list .name-text").all()]

    def edit_order():
        return [i.input_value() for i in page.locator("#habit-list .edit-row:not(.adding) input").all()]

    def edit(section):
        page.click(f"[data-edit={section}] .pen-button")

    def finish(section):
        page.click(f"[data-edit={section}] [aria-label='Done editing']")

    check("move buttons hidden until editing", page.locator("button[aria-label$=' down']").count() == 0)
    edit("habits")
    items = page.locator("#habit-list .edit-row")
    check("first can't move up, last can't move down", items.nth(0).locator("button[aria-label$=' up']").is_disabled() and items.nth(2).locator("button[aria-label$=' down']").is_disabled()
          and not items.nth(0).locator("button[aria-label$=' down']").is_disabled())
    items.nth(0).locator("button[aria-label$=' down']").click()
    page.wait_for_function("document.querySelector('#habit-list .edit-row input').value === 'Run'")
    check("move down", edit_order() == ["Run", "Read", "Stretch"], str(edit_order()))
    items.nth(2).locator("button[aria-label$=' up']").click()
    page.wait_for_function("document.querySelectorAll('#habit-list .edit-row input')[1].value === 'Stretch'")
    items.nth(1).locator("button[aria-label$=' up']").click()
    page.wait_for_function("document.querySelector('#habit-list .edit-row input').value === 'Stretch'")
    check("move up twice", edit_order() == ["Stretch", "Run", "Read"], str(edit_order()))
    check("order saved on the server", [h["name"] for h in api("GET", "/habits")] == ["Stretch", "Run", "Read"])
    finish("habits")
    page.reload()
    page.wait_for_selector("#habit-list .habit")
    check("order survives a reload", order() == ["Stretch", "Run", "Read"], str(order()))
    edit("habits")
    page.click("[data-edit=habits] [aria-label='Add a habit']")
    page.keyboard.type("Newest")
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelectorAll('#habit-list .edit-row:not(.adding)').length === 4")
    check("a new habit goes last", edit_order() == ["Stretch", "Run", "Read", "Newest"], str(edit_order()))

    # ---------- removing a habit ----------
    pen = page.locator("[data-edit=habits] .edit-tools")
    check("the edit tools sit beside the Habits heading", pen.bounding_box()["y"] < page.locator("#habit-list").bounding_box()["y"])
    check("× is shown on every habit while editing", page.locator("#habit-list .delete").count() == 4)
    newest = api("GET", "/habits")[3]["id"]
    api("PUT", f"/habits/{newest}/history/{day(0)}", {"done": True})
    remove = page.locator("#habit-list .edit-row").nth(3).locator(".delete")
    remove.click()
    remove.click()
    page.wait_for_function("document.querySelectorAll('#habit-list .edit-row:not(.adding)').length === 3")
    check("habit removed from the list and the server", edit_order() == ["Stretch", "Run", "Read"] and [h["name"] for h in api("GET", "/habits")] == ["Stretch", "Run", "Read"])
    page.click("[data-edit=habits] [aria-label='Add a habit']")
    page.keyboard.type("Newest")
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelectorAll('#habit-list .edit-row:not(.adding)').length === 4")
    check("its history went with it", api("GET", "/habits")[3]["done"] == [])
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    check("Escape leaves editing", page.locator("#habit-list .delete").count() == 0 and page.locator("#habit-list .habit").count() == 4)

    # ---------- areas: in the habits panel, behind More ----------
    check("no area on the sheet", page.locator("#habit-list .name .label").count() == 0)
    edit("habits")
    page.click("[data-edit=habits] >> text=More")
    rows = page.locator("#habit-edit li")

    def set_area(i, label):
        rows.nth(i).locator(".area-choice button", has_text=label).click()
        page.wait_for_timeout(250)

    check("four areas offered", [b.inner_text().lower() for b in rows.nth(0).locator(".area-choice button").all()] == ["body", "mind", "people", "learning"])
    set_area(0, "Body")
    check("area saved and shown as chosen", api("GET", "/habits")[0]["area"] == "body"
          and rows.nth(0).locator(".area-choice button[aria-checked=true]").inner_text().lower() == "body")
    set_area(0, "Body")
    check("pressing the chosen area again clears it", api("GET", "/habits")[0]["area"] is None)
    set_area(0, "Body")
    set_area(1, "Mind")
    set_area(2, "Learning")
    set_area(2, "Body")
    check("areas per habit", [(h["name"], h["area"]) for h in api("GET", "/habits")] == [("Stretch", "body"), ("Run", "mind"), ("Read", "body"), ("Newest", None)],
          str([(h["name"], h["area"]) for h in api("GET", "/habits")]))
    page.keyboard.press("Escape")
    finish("habits")
    check("order and names untouched by setting areas", order() == ["Stretch", "Run", "Read", "Newest"])

    # ---------- people ----------
    people = page.locator("#people-list .task")
    check("people list starts with a hint", "pencil" in page.inner_text("#people-list").lower())
    edit("people")
    page.click("[data-edit=people] [aria-label='Add a person']")
    for name in ("Mum", "Sam", "<b>Dad</b>"):
        page.keyboard.type(name)
        page.keyboard.press("Enter")
        page.wait_for_function("n => [...document.querySelectorAll('#people-list .edit-row input')].some(e => e.value === n && e.dataset.id)", arg=name)
    finish("people")
    ids = {t["name"]: t["id"] for t in api("GET", "/tasks") if t["kind"] == "person"}
    check("people are saved as people, not tasks", set(ids) == {"Mum", "Sam", "<b>Dad</b>"} and page.locator("#task-list .task").count() == 1)
    api("PATCH", f"/tasks/{ids['Mum']}", {"last_done": day(20)})
    api("PATCH", f"/tasks/{ids['Sam']}", {"last_done": day(3)})
    page.reload()
    page.wait_for_selector("#people-list .task")

    def people_rows():
        return [(r.locator(".name").inner_text(), " ".join(e.inner_text().lower() for e in r.locator(".since > *").all())) for r in people.all()]
    check("longest-ago first, never at the top", people_rows() == [("<b>Dad</b>", "never"), ("Mum", "20 days ago"), ("Sam", "3 days ago")], str(people_rows()))
    check("names are literal text", page.locator("#people-list b b, #people-list .name b").count() == 0)
    check("the heading counts them", page.inner_text("#people-count") == "3")
    people.nth(1).locator("button").click()
    page.wait_for_function("document.querySelectorAll('#people-list .name')[2].textContent === 'Mum'")
    check("in touch today moves them to the bottom", people_rows() == [("<b>Dad</b>", "never"), ("Sam", "3 days ago"), ("Mum", "today")], str(people_rows()))
    mum = [t for t in api("GET", "/tasks") if t["name"] == "Mum"][0]
    check("logged on the local date", mum["last_done"] == day(0) and mum["log"] == [day(20), day(0)], str(mum))
    check("button becomes Undo", people.nth(2).locator("button").inner_text().lower() == "undo" and people.nth(0).locator("button").inner_text().lower() == "in touch")
    people.nth(2).locator("button").click()
    page.wait_for_function("document.querySelectorAll('#people-list .name')[1].textContent === 'Mum'")
    check("undo puts them back", people_rows() == [("<b>Dad</b>", "never"), ("Mum", "20 days ago"), ("Sam", "3 days ago")], str(people_rows()))

    edit("people")
    page.click("[data-edit=people] [aria-label='Add a person']")
    page.keyboard.type("Mum")
    page.keyboard.press("Enter")
    page.wait_for_selector("#error:not([hidden])")
    check("duplicate person is refused with a clear message", page.inner_text("#error") == "Person already exists", page.inner_text("#error"))
    page.keyboard.press("Escape")
    finish("people")
    edit("tasks")
    page.click("[data-edit=tasks] [aria-label='Add a task']")
    page.keyboard.type("Mum")
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelectorAll('#task-list .edit-row:not(.adding)').length === 2")
    finish("tasks")
    check("the same name can be a task as well", page.locator("#people-list .task").count() == 3 and page.locator("#task-list .task").count() == 2)

    edit("people")
    box = page.locator("#people-list .edit-row").nth(2).locator("input")
    check("editing shows each person in a box", box.input_value() == "Sam")
    box.fill("Samuel")
    box.press("Enter")
    page.wait_for_function("[...document.querySelectorAll('#people-list .edit-row input')].some(e => e.value === 'Samuel')")
    page.wait_for_timeout(200)
    gone = page.locator("#people-list .edit-row").nth(0).locator(".delete")
    gone.click()
    gone.click()
    page.wait_for_function("document.querySelectorAll('#people-list .edit-row:not(.adding)').length === 2")
    finish("people")
    left = [(t["name"], t["kind"], t["last_done"]) for t in api("GET", "/tasks") if t["kind"] == "person"]
    check("rename and delete work for people", left == [("Mum", "person", day(20)), ("Samuel", "person", day(3))], str(left))
    api("PATCH", f"/tasks/{ids['Sam']}", {"last_done": day(13)})
    api("PATCH", f"/tasks/{ids['Sam']}", {"last_done": day(3)})

    # history for the area figures: Stretch (body) every day, Read (body) never, Run (mind) 6 of the last 30
    by_name = {h["name"]: h["id"] for h in api("GET", "/habits")}
    for back in range(30):
        api("PUT", f"/habits/{by_name['Stretch']}/history/{day(back)}", {"done": True})
    for back in range(0, 30, 5):
        api("PUT", f"/habits/{by_name['Run']}/history/{day(back)}", {"done": True})

    # ---------- Record: ratings over time, in the Full record panel ----------
    # today okay (set above), yesterday note only; then a known pattern over the last 30 days
    pattern = {2: 3, 3: 3, 4: 1, 5: 2, 6: 3, 8: 1, 12: 3, 20: 2, 29: 1}
    for back, rating in pattern.items():
        api("PUT", f"/days/{day(back)}", {"rating": rating})
    api("PUT", f"/days/{day(4)}", {"note": "Argument at work.\nWent to bed early."})
    api("PUT", f"/days/{day(12)}", {"note": "Best day in weeks"})
    api("PUT", f"/days/{day(150)}", {"rating": 3, "note": "Long ago"})
    page.reload()
    page.wait_for_selector("#habit-list .habit")
    page.click("#periods >> text=30D")

    def rated():
        """The rating squares in the Full record: how many of each, opened and closed again"""
        page.click("#open-record")
        counts = [page.locator(f"#rating-calendar .fill-{n}").count() for n in (1, 2, 3)]
        page.locator("#panel-record .panel-close").click()
        return counts
    # 30d: good = 2,3,6,12 -> 4 ; okay = today,5,20 -> 3 ; bad = 4,8,29 -> 3
    check("30d: coloured squares per rating", rated() == [3, 3, 4], str(rated()))
    page.click("#open-record")
    cal = page.locator("#rating-calendar")
    check("30d: a square per day", cal.locator(".cell").count() == 30)
    fills = {n: page.evaluate("n => getComputedStyle(document.querySelector('#rating-calendar .fill-' + n)).fill", n) for n in (1, 2, 3)}
    check("red / yellow / green", fills == {1: "rgb(165, 46, 24)", 2: "rgb(210, 160, 32)", 3: "rgb(46, 156, 134)"}, str(fills))
    hs = {n: cal.locator(f".fill-{n}").first.bounding_box()["height"] for n in (1, 2, 3)}
    check("square height also encodes the rating", hs[1] < hs[2] < hs[3], str(hs))
    tips = [c.get_attribute("data-tip") for c in cal.locator(".cell").all()]
    check("tooltips name the rating", tips[-1] == "Sun 11 Oct · okay" and tips[-2] == "Sat 10 Oct · not rated" and tips[0] == "Sat 12 Sep · bad", f"{tips[0]} | {tips[-2]} | {tips[-1]}")
    check("the record lists the latest notes", page.locator("#recent-notes .note").count() == 3)
    page.click("#open-notes")
    notes = [[x for x in n.inner_text().split("\n") if x.strip()] for n in page.locator("#notes .note").all()]
    check("notes listed newest first with their rating", [n[0].lower() for n in notes] == ["sat 10 oct · not rated", "wed 7 oct · bad", "tue 29 sep · good"], str(notes))
    check("note text is shown literally with line breaks", notes[1][2:] == ["Argument at work.", "Went to bed early."] and notes[0][2] == "Yesterday was better", str(notes))
    check("no markup injected from notes", page.locator("#notes b, #notes img").count() == 0)
    page.screenshot(path="/shots/notes-panel.png")
    page.locator("#notes .note").nth(1).locator("text=Change").click()
    page.wait_for_function("document.getElementById('day-note').value.startsWith('Argument')")
    check("Change on a note shows that day, ready to edit", page.is_hidden("#panel-notes") and page.inner_text("#day-label").lower() == "4 days ago")
    page.click("#day-today")
    page.wait_for_function("document.getElementById('day-label').innerText === ''")

    # ---------- pressing a day in the ledger ----------
    page.locator(".habit").first.locator(".cells > i").nth(25).click()
    page.wait_for_function("document.getElementById('day-label').innerText.toLowerCase() === '4 days ago'")
    check("pressing a square shows that day and changes nothing", page.locator("#day-heads .selected").get_attribute("data-day") == day(4) and day(4) in api("GET", "/habits")[0]["done"])
    check("its column is the outlined one", page.locator(".habit").first.locator(".selected").get_attribute("data-day") == day(4))
    page.click("#day-today")
    page.wait_for_function("document.getElementById('day-label').innerText === ''")

    # ---------- Record: areas and people (still on 30 days) ----------
    page.click("#open-record")
    areas = [(" ".join(r.inner_text().lower().split()), r.get_attribute("data-tip")) for r in page.locator("#areas .weekday").all()]
    check("area rows and rates", [a[0] for a in areas] == ["body 50%", "mind 20%", "people —", "learning —", "no area 0%"], str([a[0] for a in areas]))
    check("area tooltips carry the counts", areas[0][1] == "Body · 30 of 60 · 2 habits" and areas[1][1] == "Mind · 6 of 30 · 1 habit" and areas[2][1] == "People · no habits", str([a[1] for a in areas]))
    widths = [page.evaluate("i => document.querySelectorAll('#areas .track div')[i].getBoundingClientRect().width / document.querySelectorAll('#areas .track')[i].getBoundingClientRect().width", i) for i in range(5)]
    check("bar lengths match the rates", abs(widths[0] - 0.5) < 0.01 and abs(widths[1] - 0.2) < 0.01 and widths[2] == 0 and widths[4] == 0, str(widths))
    check("the note says what is neglected", page.inner_text("#area-note") == "Nothing is tracked for People or Learning. Mind is getting the least attention.", page.inner_text("#area-note"))
    page.keyboard.press("Escape")
    edit("people")
    page.click("[data-edit=people] >> text=More")
    plogs = [[x for x in l.inner_text().split("\n") if x.strip()] for l in page.locator("#people-logs .log").all()]
    check("people log in the people panel", [(l[0], l[1].lower()) for l in plogs] == [("Mum", "in touch 1 time"), ("Samuel", "in touch 2 times")]
          and plogs[0][2] == "Last on Mon 21 Sep, 20 days ago" and plogs[1][2] == "Last on Thu 8 Oct, 3 days ago · about every 10 days", str(plogs))
    page.keyboard.press("Escape")
    finish("people")
    edit("tasks")
    page.click("[data-edit=tasks] >> text=More")
    tlogs = [l.locator(".name").inner_text() for l in page.locator("#logs .log").all()]
    check("tasks and people stay in separate logs", tlogs == ["Water mom's plants", "Mum"], str(tlogs))
    page.keyboard.press("Escape")
    finish("tasks")

    page.click("#periods >> text=7D")
    # 7d = today..6 ago: good 2,3,6 ; okay today,5 ; bad 4
    check("7d rating counts", rated() == [1, 2, 3], str(rated()))
    page.click("#open-record")
    check("7d notes", page.locator("#recent-notes .note").count() == 2)
    page.keyboard.press("Escape")
    page.click("#periods >> text=90D")
    check("90d: all rated days", sum(rated()) == 10)
    page.click("#periods >> text=All")
    check("all time reaches back to the oldest rated day", page.get_attribute("#record", "data-tip") == "14 May 2026 to 11 October 2026" and rated()[2] == 5, f"{page.get_attribute('#record', 'data-tip')} {rated()}")
    page.click("#open-record")
    page.click("#open-notes")
    check("oldest note shown under all time", page.locator("#notes .note").last.inner_text().strip().endswith("Long ago"))
    page.keyboard.press("Escape")

    # ---------- phone, dark ----------
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    for period in ("30D", "All"):
        page.click(f"#periods >> text={period}")
        page.wait_for_timeout(100)
        sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        check(f"phone: no sideways scroll on {period}", sw <= cw, f"{sw} > {cw}")
    page.click("#periods >> text=30D")
    page.screenshot(path="/shots/today-phone2.png", full_page=True)
    edit("habits")
    sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    check("phone: no sideways scroll while editing", sw <= cw, f"{sw} > {cw}")
    page.screenshot(path="/shots/editing-phone.png", full_page=True)
    finish("habits")
    h0 = note.bounding_box()["height"]
    note.fill("One\nTwo\nThree\nFour\nFive")
    check("phone: the note box grows with the text", note.bounding_box()["height"] > h0 + 40)
    note.fill("")
    note.blur()
    page.set_viewport_size({"width": 1280, "height": 800})
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(400)
    page.click("#open-record")
    dark = {n: page.evaluate("n => getComputedStyle(document.querySelector('#rating-calendar .fill-' + n)).fill", n) for n in (1, 2, 3)}
    check("dark mode uses its own rating colours", dark == {1: "rgb(217, 83, 44)", 2: "rgb(201, 154, 44)", 3: "rgb(47, 159, 132)"}, str(dark))
    page.screenshot(path="/shots/record-panel-dark.png")
    page.keyboard.press("Escape")

    check("no script alerts, no page errors", alerts == [] and errors == [], f"{alerts} {errors}")
    browser.close()

print(f"\n{len(failures)} failed: {failures}" if failures else "\nall passed")
sys.exit(1 if failures else 0)
