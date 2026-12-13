import importlib
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load_app(monkeypatch, tmp_path, backup_keep="0"):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "data.db"))
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("BACKUP_KEEP", backup_keep)
    import app
    return importlib.reload(app)


@pytest.fixture
def client(monkeypatch, tmp_path):
    return load_app(monkeypatch, tmp_path).app.test_client()


# The schema the app created before versioning was introduced
def make_legacy_db(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE habits (id INTEGER PRIMARY KEY, name TEXT UNIQUE, history TEXT);
        CREATE TABLE tasks (id INTEGER PRIMARY KEY, name TEXT UNIQUE, last_done DATE);
        CREATE TABLE habit_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, habit_name TEXT, date TEXT, status INTEGER,
            UNIQUE(habit_name, date));
        INSERT INTO habits VALUES (3, 'Read', '0,0'), (7, 'Run', '0,0');
        INSERT INTO tasks VALUES (2, 'Mow lawn', '2026-10-01');
        INSERT INTO habit_history (habit_name, date, status) VALUES
            ('Read', '2026-10-08', 1), ('Read', '2026-10-09', 0), ('Read', '2026-10-10', 1),
            ('Run', '2026-10-10', 1), ('Deleted habit', '2026-10-10', 1);
    """)
    conn.commit()
    conn.close()


def test_index_serves_local_assets_only(client):
    html = client.get('/').get_data(as_text=True)
    assert 'https://' not in html and 'http://' not in html
    for asset in ('style.css', 'script.js', 'fonts/fraunces-latin-full-normal.woff2'):
        assert client.get(f'/static/{asset}').status_code == 200


def test_habit_lifecycle(client):
    assert client.get('/habits').get_json() == []
    res = client.post('/habits', json={"name": "  Read  ", "created": "2026-10-01"})
    assert res.status_code == 201
    habit = res.get_json()
    assert habit["name"] == "Read"
    assert habit["created"] == "2026-10-01" and habit["done"] == [] and habit["area"] is None
    assert client.post('/habits', json={"name": "Other", "created": "soon"}).status_code == 400

    assert client.post('/habits', json={"name": "Read"}).status_code == 409
    assert client.post('/habits', json={"name": "   "}).status_code == 400
    assert client.post('/habits', json={}).status_code == 400
    assert client.post('/habits', data="not json").status_code == 400

    url = f'/habits/{habit["id"]}/history/2026-10-10'
    assert client.put(url, json={"done": True}).status_code == 200
    assert client.put(url, json={"done": True}).status_code == 200  # idempotent
    assert client.get('/habits').get_json() == [
        {"id": habit["id"], "name": "Read", "created": "2026-10-01", "area": None, "done": ["2026-10-10"]}]
    assert client.put(url, json={"done": False}).status_code == 200
    assert client.get('/habits').get_json()[0]["done"] == []


def test_habit_day_validation(client):
    habit_id = client.post('/habits', json={"name": "Read"}).get_json()["id"]
    assert client.put(f'/habits/{habit_id}/history/2026-02-30', json={"done": True}).status_code == 400
    assert client.put(f'/habits/{habit_id}/history/20261010', json={"done": True}).status_code == 400
    assert client.put(f'/habits/{habit_id}/history/2026-10-10', json={"done": 1}).status_code == 400
    assert client.put(f'/habits/{habit_id}/history/2026-10-10', json={}).status_code == 400
    assert client.put('/habits/999/history/2026-10-10', json={"done": True}).status_code == 404


def test_rename_habit_keeps_history(client):
    a = client.post('/habits', json={"name": "Read"}).get_json()["id"]
    client.post('/habits', json={"name": "Run"})
    client.put(f'/habits/{a}/history/2026-10-10', json={"done": True})

    assert client.patch(f'/habits/{a}', json={"name": "Run"}).status_code == 409
    assert client.patch(f'/habits/{a}', json={"name": ""}).status_code == 400
    assert client.patch('/habits/999', json={"name": "X"}).status_code == 404
    assert client.patch(f'/habits/{a}', json={"name": "Read books"}).status_code == 200

    habits = {h["name"]: h for h in client.get('/habits').get_json()}
    assert habits["Read books"]["done"] == ["2026-10-10"]
    assert "Read" not in habits


def test_deleting_habit_deletes_its_history(client):
    habit_id = client.post('/habits', json={"name": "Read"}).get_json()["id"]
    client.put(f'/habits/{habit_id}/history/2026-10-10', json={"done": True})
    assert client.delete(f'/habits/{habit_id}').status_code == 200
    assert client.delete(f'/habits/{habit_id}').status_code == 404

    # Re-adding the same name must not bring the old check-offs back
    client.post('/habits', json={"name": "Read"})
    assert client.get('/habits').get_json()[0]["done"] == []


def test_task_lifecycle(client):
    res = client.post('/tasks', json={"name": "Water mom's plants"})
    assert res.status_code == 201
    task = res.get_json()
    assert task == {"id": task["id"], "name": "Water mom's plants", "last_done": None, "kind": "task", "log": []}
    assert client.post('/tasks', json={"name": "Water mom's plants"}).status_code == 409
    assert client.post('/tasks', json={"name": ""}).status_code == 400

    url = f'/tasks/{task["id"]}'
    assert client.patch(url, json={"last_done": "2026-10-11"}).get_json()["last_done"] == "2026-10-11"
    assert client.patch(url, json={"last_done": "yesterday"}).status_code == 400
    assert client.patch(url, json={"name": "Water plants"}).get_json() == {
        "id": task["id"], "name": "Water plants", "last_done": "2026-10-11", "kind": "task", "log": ["2026-10-11"]}
    # Every day it was done is kept, not just the latest; clearing last_done keeps the log
    client.patch(url, json={"last_done": "2026-10-13"})
    client.patch(url, json={"last_done": "2026-10-13"})
    cleared = client.patch(url, json={"last_done": None}).get_json()
    assert cleared["last_done"] is None and cleared["log"] == ["2026-10-11", "2026-10-13"]
    assert client.get('/tasks').get_json()[0]["log"] == ["2026-10-11", "2026-10-13"]
    assert client.patch('/tasks/999', json={"name": "X"}).status_code == 404

    assert client.delete(url).status_code == 200
    assert client.delete(url).status_code == 404
    assert client.get('/tasks').get_json() == []


def test_task_patch_is_all_or_nothing(client):
    a = client.post('/tasks', json={"name": "A"}).get_json()["id"]
    client.post('/tasks', json={"name": "B"})

    # Bad date: the valid name in the same request must not be applied
    assert client.patch(f'/tasks/{a}', json={"name": "C", "last_done": "nope"}).status_code == 400
    # Duplicate name: the valid date in the same request must not be applied
    assert client.patch(f'/tasks/{a}', json={"name": "B", "last_done": "2026-10-11"}).status_code == 409

    assert client.get('/tasks').get_json()[0] == {"id": a, "name": "A", "last_done": None, "kind": "task", "log": []}


def test_legacy_db_is_migrated(monkeypatch, tmp_path):
    make_legacy_db(tmp_path / "data.db")
    client = load_app(monkeypatch, tmp_path).app.test_client()

    # Ids and names survive; only status=1 rows of habits that still exist are kept
    # A habit's start date is its first check-off, and the task's last date seeds its log
    assert client.get('/habits').get_json() == [
        {"id": 3, "name": "Read", "created": "2026-10-08", "area": None, "done": ["2026-10-08", "2026-10-10"]},
        {"id": 7, "name": "Run", "created": "2026-10-10", "area": None, "done": ["2026-10-10"]},
    ]
    assert client.get('/tasks').get_json() == [
        {"id": 2, "name": "Mow lawn", "last_done": "2026-10-01", "kind": "task", "log": ["2026-10-01"]}]

    conn = sqlite3.connect(tmp_path / "data.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    tables.discard("sqlite_sequence")  # SQLite's own leftover from the old AUTOINCREMENT column
    assert tables == {"habits", "habit_history", "tasks", "task_log", "days", "tries"}
    conn.close()

    # An untouched copy of the old database is kept
    old = sqlite3.connect(tmp_path / "backups" / "data-pre-migration-v1.db")
    assert old.execute("SELECT COUNT(*) FROM habit_history").fetchone()[0] == 5
    assert old.execute("SELECT history FROM habits WHERE id = 3").fetchone()[0] == '0,0'
    old.close()


def test_migration_runs_once(monkeypatch, tmp_path):
    make_legacy_db(tmp_path / "data.db")
    client = load_app(monkeypatch, tmp_path).app.test_client()
    client.put('/habits/3/history/2026-10-11', json={"done": True})
    for name in os.listdir(tmp_path / "backups"):
        os.remove(tmp_path / "backups" / name)

    client = load_app(monkeypatch, tmp_path).app.test_client()
    assert client.get('/habits').get_json()[0]["done"] == ["2026-10-08", "2026-10-10", "2026-10-11"]
    assert os.listdir(tmp_path / "backups") == []


def test_v1_db_is_migrated(monkeypatch, tmp_path):
    conn = sqlite3.connect(tmp_path / "data.db")
    conn.executescript("""
        CREATE TABLE habits (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
        CREATE TABLE habit_history (
            habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
            date TEXT NOT NULL, PRIMARY KEY (habit_id, date));
        CREATE TABLE tasks (id INTEGER PRIMARY KEY, name TEXT UNIQUE, last_done DATE);
        INSERT INTO habits VALUES (1, 'Read'), (2, 'Never ticked');
        INSERT INTO habit_history VALUES (1, '2026-09-20'), (1, '2026-10-02');
        INSERT INTO tasks VALUES (1, 'Mow lawn', '2026-10-01'), (2, 'Never done', NULL);
        PRAGMA user_version = 1;
    """)
    conn.commit()
    conn.close()
    module = load_app(monkeypatch, tmp_path)
    client = module.app.test_client()

    habits = client.get('/habits').get_json()
    assert habits[0] == {"id": 1, "name": "Read", "created": "2026-09-20", "area": None, "done": ["2026-09-20", "2026-10-02"]}
    assert habits[1]["created"] is not None and module.is_date(habits[1]["created"])
    assert [t["log"] for t in client.get('/tasks').get_json()] == [["2026-10-01"], []]
    assert (tmp_path / "backups" / "data-pre-migration-v2.db").exists()

    # Deleting a task takes its log with it
    client.delete('/tasks/1')
    conn = sqlite3.connect(tmp_path / "data.db")
    assert conn.execute("SELECT COUNT(*) FROM task_log").fetchone()[0] == 0
    conn.close()


def test_daily_backup_and_pruning(monkeypatch, tmp_path):
    module = load_app(monkeypatch, tmp_path)
    module.app.test_client().post('/habits', json={"name": "Read"})
    monkeypatch.setattr(module, "BACKUP_KEEP", 3)

    backups = tmp_path / "backups"
    backups.mkdir()
    for day in ("2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04"):
        (backups / f"data-{day}.db").write_bytes(b"old")
    (backups / "data-pre-migration-v1.db").write_bytes(b"keep me")

    module.daily_backup()
    module.daily_backup()  # second call the same day is a no-op

    today = f"data-{module.date.today().isoformat()}.db"
    assert sorted(os.listdir(backups)) == sorted(
        ["data-2020-01-03.db", "data-2020-01-04.db", today, "data-pre-migration-v1.db"])
    copy = sqlite3.connect(backups / today)
    assert copy.execute("SELECT name FROM habits").fetchall() == [("Read",)]
    copy.close()


def test_reordering_habits(client):
    a, b, c = (client.post('/habits', json={"name": n}).get_json()["id"] for n in ("A", "B", "C"))
    assert [h["name"] for h in client.get('/habits').get_json()] == ["A", "B", "C"]

    assert client.put('/habits/order', json={"ids": [c, a, b]}).status_code == 200
    assert [h["name"] for h in client.get('/habits').get_json()] == ["C", "A", "B"]

    # A new habit goes last; a deleted one leaves the rest in order
    d = client.post('/habits', json={"name": "D"}).get_json()["id"]
    client.delete(f'/habits/{a}')
    assert [h["name"] for h in client.get('/habits').get_json()] == ["C", "B", "D"]

    for bad in ([c, b], [c, b, d, d], [c, b, d, 999], "cbd", None):
        assert client.put('/habits/order', json={"ids": bad}).status_code == 400
    assert [h["name"] for h in client.get('/habits').get_json()] == ["C", "B", "D"]


def test_undoing_a_task(client):
    task_id = client.post('/tasks', json={"name": "Mow lawn"}).get_json()["id"]
    client.patch(f'/tasks/{task_id}', json={"last_done": "2026-10-01"})
    client.patch(f'/tasks/{task_id}', json={"last_done": "2026-10-11"})

    # Undoing the latest falls back to the time before
    undone = client.delete(f'/tasks/{task_id}/log/2026-10-11').get_json()
    assert undone == {"id": task_id, "name": "Mow lawn", "last_done": "2026-10-01", "kind": "task", "log": ["2026-10-01"]}
    assert client.get('/tasks').get_json()[0]["last_done"] == "2026-10-01"

    # Undoing a day that was never logged changes nothing; undoing the only one leaves "never"
    assert client.delete(f'/tasks/{task_id}/log/2026-10-05').get_json()["last_done"] == "2026-10-01"
    assert client.delete(f'/tasks/{task_id}/log/2026-10-01').get_json() == {
        "id": task_id, "name": "Mow lawn", "last_done": None, "kind": "task", "log": []}
    assert client.delete('/tasks/999/log/2026-10-01').status_code == 404


def test_day_rating_and_note(client):
    assert client.get('/days').get_json() == []
    assert client.put('/days/2026-10-11', json={"rating": 3}).get_json() == {"date": "2026-10-11", "rating": 3, "note": ""}
    # Each field is saved on its own without wiping the other
    assert client.put('/days/2026-10-11', json={"note": "  Long walk, slept well.  "}).get_json() == {
        "date": "2026-10-11", "rating": 3, "note": "Long walk, slept well."}
    assert client.put('/days/2026-10-11', json={"rating": 1}).get_json()["note"] == "Long walk, slept well."
    client.put('/days/2026-10-09', json={"note": "<b>it's</b> \"quoted\""})
    assert client.get('/days').get_json() == [
        {"date": "2026-10-09", "rating": None, "note": "<b>it's</b> \"quoted\""},
        {"date": "2026-10-11", "rating": 1, "note": "Long walk, slept well."},
    ]

    # Clearing the rating keeps the note; clearing both removes the day
    assert client.put('/days/2026-10-11', json={"rating": None}).get_json()["note"] == "Long walk, slept well."
    client.put('/days/2026-10-11', json={"note": ""})
    assert [d["date"] for d in client.get('/days').get_json()] == ["2026-10-09"]

    for bad in ({"rating": 0}, {"rating": 4}, {"rating": "3"}, {"rating": True}, {"rating": 2.0}, {"note": 5}, {"note": "x" * 5001}):
        assert client.put('/days/2026-10-11', json=bad).status_code == 400, bad
    assert client.put('/days/2026-13-01', json={"rating": 2}).status_code == 400
    assert [d["date"] for d in client.get('/days').get_json()] == ["2026-10-09"]


def test_v2_db_is_migrated(monkeypatch, tmp_path):
    conn = sqlite3.connect(tmp_path / "data.db")
    conn.executescript("""
        CREATE TABLE habits (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, created TEXT);
        CREATE TABLE habit_history (
            habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
            date TEXT NOT NULL, PRIMARY KEY (habit_id, date));
        CREATE TABLE tasks (id INTEGER PRIMARY KEY, name TEXT UNIQUE, last_done DATE);
        CREATE TABLE task_log (
            task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            date TEXT NOT NULL, PRIMARY KEY (task_id, date));
        INSERT INTO habits VALUES (4, 'Run', '2026-09-01'), (2, 'Read', '2026-09-01'), (9, 'Stretch', '2026-10-01');
        INSERT INTO habit_history VALUES (2, '2026-10-02');
        INSERT INTO tasks VALUES (1, 'Mow lawn', '2026-10-01');
        INSERT INTO task_log VALUES (1, '2026-10-01');
        PRAGMA user_version = 2;
    """)
    conn.commit()
    conn.close()
    client = load_app(monkeypatch, tmp_path).app.test_client()

    # Habits keep the order they were shown in before (by id) and nothing else changes
    assert client.get('/habits').get_json() == [
        {"id": 2, "name": "Read", "created": "2026-09-01", "area": None, "done": ["2026-10-02"]},
        {"id": 4, "name": "Run", "created": "2026-09-01", "area": None, "done": []},
        {"id": 9, "name": "Stretch", "created": "2026-10-01", "area": None, "done": []},
    ]
    assert client.get('/tasks').get_json() == [{"id": 1, "name": "Mow lawn", "last_done": "2026-10-01", "kind": "task", "log": ["2026-10-01"]}]
    assert client.get('/days').get_json() == []
    assert (tmp_path / "backups" / "data-pre-migration-v3.db").exists()
    assert client.put('/habits/order', json={"ids": [9, 2, 4]}).status_code == 200
    assert [h["id"] for h in client.get('/habits').get_json()] == [9, 2, 4]


def test_habit_areas(client):
    a = client.post('/habits', json={"name": "Run", "area": "body"}).get_json()
    assert a["area"] == "body"
    b = client.post('/habits', json={"name": "Read"}).get_json()
    assert b["area"] is None
    assert client.post('/habits', json={"name": "X", "area": "finance"}).status_code == 400

    # Area and name can each be changed on their own
    assert client.patch(f'/habits/{b["id"]}', json={"area": "learning"}).get_json() == {"id": b["id"], "name": "Read", "area": "learning"}
    assert client.patch(f'/habits/{b["id"]}', json={"name": "Read books"}).get_json() == {"id": b["id"], "name": "Read books", "area": "learning"}
    assert client.patch(f'/habits/{b["id"]}', json={"area": None}).get_json()["area"] is None
    assert client.patch(f'/habits/{b["id"]}', json={"area": "Body"}).status_code == 400
    assert client.patch('/habits/999', json={"area": "body"}).status_code == 404

    # A bad area must not let a good name through, and a duplicate name must not let a good area through
    assert client.patch(f'/habits/{b["id"]}', json={"name": "Novels", "area": "nope"}).status_code == 400
    assert client.patch(f'/habits/{b["id"]}', json={"name": "Run", "area": "mind"}).status_code == 409
    assert [(h["name"], h["area"]) for h in client.get('/habits').get_json()] == [("Run", "body"), ("Read books", None)]


def test_people_are_a_separate_list(client):
    mum = client.post('/tasks', json={"name": "Mum", "kind": "person"}).get_json()
    assert mum == {"id": mum["id"], "name": "Mum", "last_done": None, "kind": "person", "log": []}
    # The same name may be on both lists, but not twice on one
    assert client.post('/tasks', json={"name": "Mum"}).status_code == 201
    dup = client.post('/tasks', json={"name": "Mum", "kind": "person"})
    assert dup.status_code == 409 and dup.get_json() == {"error": "Person already exists"}
    assert client.post('/tasks', json={"name": "", "kind": "person"}).get_json() == {"error": "Person name is required"}
    assert client.post('/tasks', json={"name": "Sam", "kind": "pet"}).status_code == 400

    # Being in touch, undoing it, renaming and deleting all work as they do for tasks
    url = f'/tasks/{mum["id"]}'
    client.patch(url, json={"last_done": "2026-10-01"})
    assert client.patch(url, json={"last_done": "2026-10-11"}).get_json()["log"] == ["2026-10-01", "2026-10-11"]
    assert client.delete(f'{url}/log/2026-10-11').get_json() == {
        "id": mum["id"], "name": "Mum", "last_done": "2026-10-01", "kind": "person", "log": ["2026-10-01"]}
    sam = client.post('/tasks', json={"name": "Sam", "kind": "person"}).get_json()
    assert client.patch(f'/tasks/{sam["id"]}', json={"name": "Mum"}).get_json() == {"error": "Person already exists"}
    assert client.patch(url, json={"name": "Mum and Dad"}).get_json()["kind"] == "person"
    assert [(t["name"], t["kind"]) for t in client.get('/tasks').get_json()] == [
        ("Mum and Dad", "person"), ("Mum", "task"), ("Sam", "person")]
    assert client.delete(url).status_code == 200


def test_v3_db_is_migrated(monkeypatch, tmp_path):
    conn = sqlite3.connect(tmp_path / "data.db")
    conn.executescript("""
        CREATE TABLE habits (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, created TEXT, position INTEGER);
        CREATE TABLE habit_history (
            habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
            date TEXT NOT NULL, PRIMARY KEY (habit_id, date));
        CREATE TABLE tasks (id INTEGER PRIMARY KEY, name TEXT UNIQUE, last_done DATE);
        CREATE TABLE task_log (
            task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            date TEXT NOT NULL, PRIMARY KEY (task_id, date));
        CREATE TABLE days (date TEXT PRIMARY KEY, rating INTEGER, note TEXT NOT NULL DEFAULT '');
        INSERT INTO habits VALUES (1, 'Run', '2026-09-01', 2), (2, 'Read', '2026-09-01', 1);
        INSERT INTO habit_history VALUES (2, '2026-10-02');
        INSERT INTO tasks VALUES (5, 'Mow lawn', '2026-10-09'), (8, 'Call bank', NULL);
        INSERT INTO task_log VALUES (5, '2026-10-01'), (5, '2026-10-09');
        INSERT INTO days VALUES ('2026-10-09', 3, 'A good one');
        PRAGMA user_version = 3;
    """)
    conn.commit()
    conn.close()
    client = load_app(monkeypatch, tmp_path).app.test_client()

    assert client.get('/habits').get_json() == [
        {"id": 2, "name": "Read", "created": "2026-09-01", "area": None, "done": ["2026-10-02"]},
        {"id": 1, "name": "Run", "created": "2026-09-01", "area": None, "done": []},
    ]
    # Rebuilding the tasks table must keep ids, kinds default to task, and above all keep the log
    assert client.get('/tasks').get_json() == [
        {"id": 5, "name": "Mow lawn", "last_done": "2026-10-09", "kind": "task", "log": ["2026-10-01", "2026-10-09"]},
        {"id": 8, "name": "Call bank", "last_done": None, "kind": "task", "log": []},
    ]
    assert client.get('/days').get_json() == [{"date": "2026-10-09", "rating": 3, "note": "A good one"}]
    assert (tmp_path / "backups" / "data-pre-migration-v4.db").exists()

    # The log is still tied to its task after the rebuild: deleting the task removes it
    client.delete('/tasks/5')
    conn = sqlite3.connect(tmp_path / "data.db")
    assert conn.execute("SELECT COUNT(*) FROM task_log").fetchone()[0] == 0
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_refuses_a_database_newer_than_the_code(monkeypatch, tmp_path):
    module = load_app(monkeypatch, tmp_path)
    conn = sqlite3.connect(tmp_path / "data.db")
    conn.execute(f"PRAGMA user_version = {module.SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="schema version"):
        load_app(monkeypatch, tmp_path)
    conn = sqlite3.connect(tmp_path / "data.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == module.SCHEMA_VERSION + 1
    conn.close()
    # Leave the module importable for the tests that follow
    os.remove(tmp_path / "data.db")
    load_app(monkeypatch, tmp_path)


def test_things_to_try(client):
    assert client.get('/tries').get_json() == []
    a = client.post('/tries', json={"title": "  Pottery class  ", "kind": "hobby", "created": "2026-10-01"}).get_json()
    assert a == {"id": a["id"], "title": "Pottery class", "kind": "hobby", "link": None, "created": "2026-10-01",
                 "done": None, "rating": None, "note": ""}
    # The same thing can be listed twice, and a kind is optional
    assert client.post('/tries', json={"title": "Pottery class"}).get_json()["kind"] is None

    for bad in ({"title": ""}, {"title": "   "}, {}, {"title": 5}, {"title": "x" * 301}, {"title": "X", "kind": "sport"},
                {"title": "X", "created": "soon"}):
        assert client.post('/tries', json=bad).status_code == 400, bad

    url = f'/tries/{a["id"]}'
    done = client.patch(url, json={"done": "2026-10-11"}).get_json()
    assert done["done"] == "2026-10-11" and done["rating"] is None
    assert client.patch(url, json={"rating": 3}).get_json()["done"] == "2026-10-11"
    full = client.patch(url, json={"note": "  Messy, loved it.  ", "title": "Pottery taster", "kind": "experience"}).get_json()
    assert full == {"id": a["id"], "title": "Pottery taster", "kind": "experience", "link": None, "created": "2026-10-01",
                    "done": "2026-10-11", "rating": 3, "note": "Messy, loved it."}
    # Un-doing keeps what was written about it
    undone = client.patch(url, json={"done": None}).get_json()
    assert undone["done"] is None and undone["rating"] == 3 and undone["note"] == "Messy, loved it."
    assert client.patch(url, json={"kind": None, "rating": None}).get_json()["kind"] is None

    for bad in ({"title": ""}, {"kind": "sport"}, {"done": "yesterday"}, {"rating": 4}, {"rating": True}, {"note": 5},
                {"link": "javascript:alert(1)"}, {"link": "ftp://example.com"}):
        assert client.patch(url, json=bad).status_code == 400, bad
    # One bad field stops the whole update
    assert client.patch(url, json={"title": "Changed", "rating": 9}).status_code == 400
    assert client.get('/tries').get_json()[0]["title"] == "Pottery taster"

    assert client.patch('/tries/999', json={"title": "X"}).status_code == 404
    assert client.delete(url).status_code == 200
    assert client.delete(url).status_code == 404
    assert len(client.get('/tries').get_json()) == 1


def test_pasting_a_link_to_try(client):
    both = client.post('/tries', json={"title": "Ramen place https://example.com/ramen?x=1 near the station"}).get_json()
    assert both["title"] == "Ramen place near the station"
    assert both["link"] == "https://example.com/ramen?x=1"
    bare = client.post('/tries', json={"title": "https://www.example.com/recipes/dal/"}).get_json()
    assert bare["title"] == "example.com/recipes/dal" and bare["link"] == "https://www.example.com/recipes/dal/"
    # Only web links are ever stored as links
    odd = client.post('/tries', json={"title": "javascript:alert(1)"}).get_json()
    assert odd["link"] is None and odd["title"] == "javascript:alert(1)"
    assert client.patch(f'/tries/{bare["id"]}', json={"link": None}).get_json()["link"] is None
    assert client.patch(f'/tries/{bare["id"]}', json={"link": "http://example.org/a"}).get_json()["link"] == "http://example.org/a"


def test_v4_db_is_migrated(monkeypatch, tmp_path):
    module = load_app(monkeypatch, tmp_path)
    client = module.app.test_client()
    client.post('/habits', json={"name": "Run", "area": "body"})
    client.post('/tasks', json={"name": "Mum", "kind": "person"})
    # Turn the fresh database back into a version 4 one
    conn = sqlite3.connect(tmp_path / "data.db")
    conn.execute("DROP TABLE tries")
    conn.execute("PRAGMA user_version = 4")
    conn.commit()
    conn.close()

    client = load_app(monkeypatch, tmp_path).app.test_client()
    assert client.get('/tries').get_json() == []
    assert client.post('/tries', json={"title": "Night market"}).status_code == 201
    assert [h["area"] for h in client.get('/habits').get_json()] == ["body"]
    assert [t["kind"] for t in client.get('/tasks').get_json()] == ["person"]
    assert (tmp_path / "backups" / "data-pre-migration-v5.db").exists()


def test_sun_location_is_optional_and_checked(monkeypatch):
    import app as app_module
    monkeypatch.delenv("SUN_LATITUDE", raising=False)
    monkeypatch.delenv("SUN_LONGITUDE", raising=False)
    assert app_module.sun_location() is None
    monkeypatch.setenv("SUN_LATITUDE", "43.65")
    monkeypatch.setenv("SUN_LONGITUDE", "-79.38")
    assert app_module.sun_location() == "43.6500,-79.3800"
    monkeypatch.setenv("SUN_LONGITUDE", "200")
    assert app_module.sun_location() is None
    monkeypatch.setenv("SUN_LONGITUDE", "west")
    assert app_module.sun_location() is None
