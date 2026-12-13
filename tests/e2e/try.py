"""Browser checks for the To try page. Run with tests/e2e/run.sh"""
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


def tries():
    return {t["title"]: t for t in api("GET", "/tries")}


with sync_playwright() as p:
    browser = p.chromium.launch()
    context = browser.new_context(timezone_id=TZ, locale="en-US", viewport={"width": 1000, "height": 1400})
    page = context.new_page()
    errors, alerts, external = [], [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("dialog", lambda d: (alerts.append(d.message), d.dismiss()))
    page.on("request", lambda r: external.append(r.url) if not r.url.startswith(BASE) else None)
    page.clock.install(time=NOW)
    page.goto(BASE)
    page.wait_for_selector("#rating button")

    lower = lambda sel: " ".join(page.inner_text(sel).lower().split())
    open_titles = lambda: [n.inner_text() for n in page.locator("#try-edit .name").all()]
    done_titles = lambda: [n.inner_text() for n in page.locator("#tried-list .name").all()]

    def open_try_panel():
        """The To try panel opens from the list's More link, shown while the list is being edited"""
        if not page.locator("[data-edit=try].editing").count():
            page.click("[data-edit=try] .pen-button")
        page.click("[data-edit=try] >> text=More")

    def stop_editing():
        if page.locator("[data-edit=try].editing").count():
            page.click("[data-edit=try] [aria-label='Done editing']")

    # ---------- on the sheet ----------
    check("the section starts empty with a hint", "add something" in lower("#try-list"))
    page.click("[data-edit=try] .pen-button")
    page.click("[data-edit=try] [aria-label='Add a thing to try']")
    page.keyboard.type("Quick idea")
    page.keyboard.press("Enter")
    page.wait_for_function("[...document.querySelectorAll('#try-list .edit-row input')].some(e => e.value === 'Quick idea' && e.dataset.id)")
    stop_editing()
    page.wait_for_selector("#try-list .task")
    check("added from the sheet", tries()["Quick idea"]["kind"] is None and page.inner_text("#try-list .name") == "Quick idea")
    api("DELETE", f"/tries/{tries()['Quick idea']['id']}")
    page.reload()
    page.wait_for_selector("#rating button")
    open_try_panel()
    check("More opens the panel", page.is_visible("#panel-try"))
    check("starts empty with a hint", lower("#try-tally") == "0 to try" and "add something" in lower("#try-edit") and lower("#tried-list") == "nothing done yet.")

    # ---------- adding ----------
    def add(text):
        page.fill("#try-input-2", text)
        page.locator("#try-form-2 button").click()
        page.wait_for_timeout(250)

    kinds = page.locator("#try-kind button")
    check("four kinds offered", [k.inner_text().lower() for k in kinds.all()] == ["place", "experience", "hobby", "recipe"])
    kinds.nth(2).click()
    add("Pottery class")
    t = tries()["Pottery class"]
    check("saved with the chosen kind and the local date", t["kind"] == "hobby" and t["created"] == day(0) and t["done"] is None, str(t))
    check("caption shows kind and date", lower("#try-edit .label") == "hobby · added sun 11 oct", lower("#try-edit .label"))
    check("the kind stays chosen for the next one", kinds.nth(2).get_attribute("aria-checked") == "true")
    kinds.nth(2).click()
    check("pressing it again clears it", page.locator("#try-kind button[aria-checked=true]").count() == 0)
    add("Night market")
    check("no kind is fine", tries()["Night market"]["kind"] is None and lower("#try-edit li:first-child .label") == "added sun 11 oct")

    kinds.nth(0).click()
    add("Ramen place https://example.com/ramen?x=1")
    t = tries()["Ramen place"]
    check("a pasted link is split from the title", t["link"] == "https://example.com/ramen?x=1" and t["kind"] == "place", str(t))
    link = page.locator("#try-edit li:first-child .label a")
    check("link opens in a new tab safely", link.get_attribute("href") == "https://example.com/ramen?x=1" and link.get_attribute("target") == "_blank" and link.get_attribute("rel") == "noopener noreferrer")
    kinds.nth(0).click()
    add('<img src=x onerror="alert(1)">')
    add("javascript:alert(2)")
    check("markup and script links are just text", open_titles()[:2] == ["javascript:alert(2)", '<img src=x onerror="alert(1)">']
          and page.locator("#try-edit img").count() == 0 and page.locator("#try-edit a").count() == 1)
    check("newest first", open_titles() == ["javascript:alert(2)", '<img src=x onerror="alert(1)">', "Ramen place", "Night market", "Pottery class"], str(open_titles()))
    check("count in the headline", lower("#try-tally") == "5 to try")

    # ---------- filtering ----------
    filters = page.locator("#try-filter button")
    check("filter choices", [f.inner_text().lower() for f in filters.all()] == ["all", "places", "experiences", "hobbies", "recipes"])
    filters.nth(3).click()
    check("filter by kind", open_titles() == ["Pottery class"] and filters.nth(3).get_attribute("aria-pressed") == "true")
    filters.nth(4).click()
    check("empty filter says so", open_titles() == [] and lower("#try-edit") == "nothing of this kind waiting.")
    filters.nth(3).click()
    page.reload()
    page.wait_for_selector("#try-list .name")
    open_try_panel()
    check("filter survives a reload",  open_titles() == ["Pottery class"])
    filters.nth(0).click()

    # ---------- doing one ----------
    page.locator("#try-edit li", has_text="Pottery class").locator(".try .box-button").click()
    page.wait_for_selector("#tried-list .try-editor")
    t = tries()["Pottery class"]
    check("done on the local date", t["done"] == day(0), str(t))
    check("moves to the Done list", done_titles() == ["Pottery class"] and "Pottery class" not in open_titles())
    check("counts update", lower("#try-tally") == "4 to try" and lower("#tried-count") == "1 done · 1 this month", lower("#tried-count"))
    check("rating and note open straight away", page.locator("#tried-list .try-editor .rating button").count() == 3 and page.is_visible("#tried-list .try-editor textarea"))
    page.locator("#tried-list .try-editor .rating button", has_text="Good").click()
    page.wait_for_function("document.querySelector('#tried-list .rating button[aria-checked=true]')")
    check("rating saved", tries()["Pottery class"]["rating"] == 3)
    note = page.locator("#tried-list .try-editor textarea")
    h0 = note.bounding_box()["height"]
    note.fill("Messy. <b>Loved</b> it.")
    page.keyboard.type(" " + "And a much longer second thought that has to wrap onto more lines than one. " * 3)
    check("note box grows with the text", note.bounding_box()["height"] > h0 + 20, f"{h0} -> {note.bounding_box()['height']}")
    note.fill("Messy. <b>Loved</b> it.")
    note.blur()
    page.wait_for_timeout(300)
    check("note saved on leaving the box", tries()["Pottery class"]["note"] == "Messy. <b>Loved</b> it.", str(tries()["Pottery class"]))
    check("editor stays open while rating and writing", page.locator("#tried-list .try-editor").count() == 1)
    page.locator("#tried-list .try >> text=Close").click()
    check("closed row shows date, rating and note", lower("#tried-list .label") == "hobby · done sun 11 oct · good" and page.inner_text("#tried-list .said") == "Messy. <b>Loved</b> it."
          and page.locator("#tried-list .label .mark.level-3").count() == 1 and page.locator("#tried-list .said b").count() == 0, lower("#tried-list .label"))
    check("it can be reopened", page.locator("#tried-list .try button").inner_text().lower() == "change")
    page.locator("#tried-list .try >> text=Change").click()
    page.locator("#tried-list >> text=Not done after all").click()
    page.wait_for_function("document.querySelectorAll('#tried-list .try').length === 0")
    t = tries()["Pottery class"]
    check("not done after all puts it back, keeping what was written", t["done"] is None and t["rating"] == 3 and "Pottery class" in open_titles(), str(t))
    page.locator("#try-edit li", has_text="Pottery class").locator(".try .box-button").click()
    page.wait_for_selector("#tried-list .try-editor")
    page.locator("#tried-list .try >> text=Close").click()

    # ---------- editing ----------
    row = page.locator("#try-edit li", has_text="Night market")
    row.locator("text=Rename").click()
    page.keyboard.type("Night market on Queen St")
    page.keyboard.press("Enter")
    page.wait_for_function("[...document.querySelectorAll('#try-edit .name')].some(e => e.textContent === 'Night market on Queen St')")
    row = page.locator("#try-edit li", has_text="Night market on Queen St")
    row.locator(".sorts button", has_text="Experience").click()
    page.wait_for_timeout(250)
    check("rename and kind change", tries()["Night market on Queen St"]["kind"] == "experience", str(tries().keys()))
    gone = page.locator("#try-edit li", has_text="javascript:alert(2)").locator("button.danger")
    gone.click()
    check("delete needs a second press", "javascript:alert(2)" in tries())
    gone.click()
    page.wait_for_function("![...document.querySelectorAll('#try-edit .name')].some(e => e.textContent === 'javascript:alert(2)')")
    check("deleted", "javascript:alert(2)" not in tries())
    page.screenshot(path="/shots/try-desktop.png", full_page=True)
    page.keyboard.press("Escape")
    stop_editing()
    page.locator("#try-list .task", has_text="Ramen place").locator("button").click()
    page.wait_for_selector("#tried-list .try-editor")
    check("Done on the sheet opens the rating in the panel", page.is_visible("#panel-try") and tries()["Ramen place"]["done"] == day(0))
    page.locator("#tried-list >> text=Not done after all").click()
    page.wait_for_function("document.querySelectorAll('#tried-list .try').length === 1")
    page.keyboard.press("Escape")

    # ---------- Record ----------
    old = api("POST", "/tries", {"title": "Sourdough", "kind": "recipe", "created": day(60)})["id"]
    api("PATCH", f"/tries/{old}", {"done": day(40), "rating": 1, "note": "Brick."})
    page.goto(BASE + "/#/record")
    page.reload()
    page.wait_for_selector("#new-things .log")
    check("an old bookmark to Record opens the full record", page.is_visible("#panel-record"))

    def show(period):
        page.keyboard.press("Escape")
        page.click(f"#periods >> text={period}")
        page.click("#open-record")

    show("30D")
    things = [[x for x in l.inner_text().split("\n") if x.strip()] for l in page.locator("#new-things .log").all()]
    check("30 days: what was tried, with rating and note", lower("#new-things-count") == "1 tried" and len(things) == 1 and things[0][0] == "Pottery class"
          and things[0][1].lower() == "hobby · sun 11 oct" and things[0][2].strip() == "Good · Messy. <b>Loved</b> it.", str(things))
    show("90D")
    names = [l.locator(".name").inner_text() for l in page.locator("#new-things .log").all()]
    check("90 days reaches the older one, newest first", names == ["Pottery class", "Sourdough"] and lower("#new-things-count") == "2 tried", str(names))
    show("7D")
    check("7 days", [l.locator(".name").inner_text() for l in page.locator("#new-things .log").all()] == ["Pottery class"])

    # ---------- phone and dark ----------
    page.set_viewport_size({"width": 390, "height": 844})
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    open_try_panel()
    page.locator("#tried-list .try >> text=Change").first.click()
    sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    check("phone: no sideways scroll with everything open", sw <= cw, f"{sw} > {cw}")
    page.screenshot(path="/shots/try-phone-editing.png", full_page=True)
    page.locator("#tried-list .try >> text=Close").click()
    page.screenshot(path="/shots/try-phone.png", full_page=True)
    page.set_viewport_size({"width": 1000, "height": 1400})
    page.keyboard.press("Escape")
    page.click("#theme-toggle")
    open_try_panel()
    page.wait_for_timeout(300)
    page.screenshot(path="/shots/try-dark.png", full_page=True)

    check("nothing left the server, no script ran, no errors", external == [] and alerts == [] and errors == [], f"{external} {alerts} {errors}")
    browser.close()

print(f"\n{len(failures)} failed: {failures}" if failures else "\nall passed")
sys.exit(1 if failures else 0)
