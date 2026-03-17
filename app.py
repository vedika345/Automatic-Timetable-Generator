from flask import Flask, request, redirect, render_template_string, send_file
import random, csv, io
from collections import defaultdict
from datetime import datetime
import pandas as pd

app = Flask(__name__)
app.secret_key = "devkey"

# ---------------- DATA STORAGE ----------------

FACULTIES = {}
ROOMS = {}
DIVISIONS = {}
SUBJECTS = {}
TIMESLOTS = {}
LESSON_INSTANCES = {}
ASSIGNMENTS = {}

Id = lambda d: str(len(d) + 1)

# ---------------- HTML ----------------

INDEX_HTML = """
<h1>Auto Timetable Generator</h1>

<h3>Create Timeslots</h3>
<form action="/set_college_hours" method="post">
Start: <input name="start" value="09:00">
End: <input name="end" value="17:00">
Slot (min): <input name="slot" value="60">
Lunch: <input name="lunch" value="13:00">
<input type="submit">
</form>

<h3>Add Room</h3>
<form action="/add_room" method="post">
Room Name: <input name="name">
Capacity: <input name="cap" value="60">
<input type="submit">
</form>

<h3>Upload Excel Files</h3>
<form action="/upload_all_excels" method="post" enctype="multipart/form-data">
Faculties: <input type="file" name="faculties" required><br><br>
Divisions: <input type="file" name="divisions" required><br><br>
Subjects: <input type="file" name="subjects" required><br><br>
<input type="submit">
</form>

<br><a href="/view">View Data & Generate</a>
"""

VIEW_HTML = """
<h2>Data Overview</h2>

<h3>Faculties</h3>
<ul>{% for v in faculties.values() %}<li>{{v}}</li>{% endfor %}</ul>

<h3>Rooms</h3>
<ul>{% for v in rooms.values() %}<li>{{v.name}}</li>{% endfor %}</ul>

<h3>Divisions</h3>
<ul>{% for v in divisions.values() %}<li>{{v.name}} - {{v.branch}} - Year {{v.year}}</li>{% endfor %}</ul>

<h3>Subjects</h3>
<ul>
{% for v in subjects.values() %}
<li>{{v.name}} - {{faculties[v.faculty_id]}} - {{v.sessions_per_week}}/week</li>
{% endfor %}
</ul>

<h3>Timeslots</h3>
<ul>{% for v in timeslots.values() %}<li>{{v.day}} {{v.start}}-{{v.end}}</li>{% endfor %}</ul>

<form action="/generate" method="post">
<button>Generate Timetable</button>
</form>

<br><a href="/">Back</a>
"""

TIMETABLE_HTML = """
<h1>Generated Timetable</h1>

{% for div_id, div_table in timetable.items() %}
<h2>{{ divisions[div_id].name }}</h2>

<table border="1" cellpadding="6">
<tr>
<th>Day/Time</th>
{% for s,e in slot_times %}
<th>{{s}}-{{e}}</th>
{% endfor %}
</tr>

{% for day in days %}
<tr>
<th>{{day}}</th>
{% for s,e in slot_times %}
<td>{{ div_table.get(day, {}).get(s, "-")|safe }}</td>
{% endfor %}
</tr>
{% endfor %}
</table>
<br><hr>
{% endfor %}

<a href="/download_csv">Download CSV</a><br>
<a href="/view">Back</a>
"""

# ---------------- UTILITIES ----------------

def clean_columns(df):
    df.columns = df.columns.str.strip().str.lower()
    return df

def parse_time(t):
    return datetime.strptime(t, "%H:%M")

# ---------------- TIMESLOTS ----------------

def generate_timeslots(start, end, slot_minutes, lunch):
    TIMESLOTS.clear()
    days = ["Monday","Tuesday","Wednesday","Thursday","Friday"]

    s = parse_time(start)
    e = parse_time(end)
    lunch_time = parse_time(lunch)

    cur = s.hour*60 + s.minute
    end_min = e.hour*60 + e.minute
    lunch_min = lunch_time.hour*60 + lunch_time.minute

    for day in days:
        temp = cur
        while temp + slot_minutes <= end_min:
            if temp == lunch_min:
                temp += slot_minutes
                continue
            sid = Id(TIMESLOTS)
            TIMESLOTS[sid] = {
                "day": day,
                "start": f"{temp//60:02}:{temp%60:02}",
                "end": f"{(temp+slot_minutes)//60:02}:{(temp+slot_minutes)%60:02}"
            }
            temp += slot_minutes

# ---------------- BUILD LESSONS ----------------

def build_lesson_instances():
    LESSON_INSTANCES.clear()
    for div_id, div in DIVISIONS.items():
        for sub_id, sub in SUBJECTS.items():
            if div["branch"] == sub["branch"] and div["year"] == sub["year"]:
                for _ in range(sub["sessions_per_week"]):
                    LESSON_INSTANCES[Id(LESSON_INSTANCES)] = {
                        "subject_id": sub_id,
                        "division_id": div_id
                    }

# ---------------- SIMPLE GENERATOR ----------------

def generate_schedule():
    assign = {}
    occ_room = defaultdict(set)
    occ_fac = defaultdict(set)
    occ_div = defaultdict(set)

    ts_ids = list(TIMESLOTS.keys())
    rm_ids = list(ROOMS.keys())

    for lid, lesson in LESSON_INSTANCES.items():
        subj = lesson["subject_id"]
        div = lesson["division_id"]
        fac = SUBJECTS[subj]["faculty_id"]

        random.shuffle(ts_ids)

        for ts in ts_ids:
            if fac in occ_fac[ts] or div in occ_div[ts]:
                continue

            for rm in rm_ids:
                if rm in occ_room[ts]:
                    continue

                assign[lid] = (ts, rm)
                occ_fac[ts].add(fac)
                occ_div[ts].add(div)
                occ_room[ts].add(rm)
                break
            if lid in assign:
                break

    return assign

# ---------------- ROUTES ----------------

@app.route("/")
def index():
    return render_template_string(INDEX_HTML)

@app.route("/set_college_hours", methods=["POST"])
def set_hours():
    generate_timeslots(
        request.form["start"],
        request.form["end"],
        int(request.form["slot"]),
        request.form["lunch"]
    )
    return redirect("/view")

@app.route("/add_room", methods=["POST"])
def add_room():
    ROOMS[Id(ROOMS)] = {
        "name": request.form["name"],
        "capacity": int(request.form["cap"])
    }
    return redirect("/")

@app.route("/upload_all_excels", methods=["POST"])
def upload():

    FACULTIES.clear()
    SUBJECTS.clear()
    DIVISIONS.clear()

    fac_df = clean_columns(pd.read_excel(request.files["faculties"]))
    div_df = clean_columns(pd.read_excel(request.files["divisions"]))
    sub_df = clean_columns(pd.read_excel(request.files["subjects"]))

    # Remove completely empty rows
    fac_df = fac_df.dropna(how="all")
    div_df = div_df.dropna(how="all")
    sub_df = sub_df.dropna(how="all")

    # ---------- FACULTIES ----------
    for _, row in fac_df.iterrows():
        if pd.isna(row.get("facultyid")) or pd.isna(row.get("facultyname")):
            continue

        FACULTIES[str(row["facultyid"]).strip()] = str(row["facultyname"]).strip()

    # ---------- DIVISIONS ----------
    for _, row in div_df.iterrows():

        if pd.isna(row.get("year")):
            continue

        DIVISIONS[Id(DIVISIONS)] = {
            "name": str(row.get("division", "")).strip(),
            "branch": str(row.get("branch", "")).strip(),
            "year": int(float(row["year"]))
        }

    # ---------- SUBJECTS ----------
    for _, row in sub_df.iterrows():

        # Skip row if sessions or year missing
        if pd.isna(row.get("sessions")) or pd.isna(row.get("year")):
            continue

        SUBJECTS[Id(SUBJECTS)] = {
            "name": str(row.get("subject", "")).strip(),
            "faculty_id": str(row.get("facultyid", "")).strip(),
            "sessions_per_week": int(float(row["sessions"])),
            "branch": str(row.get("branch", "")).strip(),
            "year": int(float(row["year"]))
        }

    return redirect("/view")


@app.route("/view")
def view():
    return render_template_string(VIEW_HTML,
        faculties=FACULTIES,
        rooms=ROOMS,
        divisions=DIVISIONS,
        subjects=SUBJECTS,
        timeslots=TIMESLOTS)

@app.route("/generate", methods=["POST"])
def generate():

    if not TIMESLOTS or not ROOMS:
        return "Add timeslots and rooms first."

    build_lesson_instances()
    ASSIGNMENTS.clear()
    ASSIGNMENTS.update(generate_schedule())

    timetable = defaultdict(lambda: defaultdict(dict))

    for lid, (ts, rm) in ASSIGNMENTS.items():
        inst = LESSON_INSTANCES[lid]
        div = inst["division_id"]
        sub = SUBJECTS[inst["subject_id"]]["name"]
        fac = FACULTIES[SUBJECTS[inst["subject_id"]]["faculty_id"]]
        room = ROOMS[rm]["name"]

        day = TIMESLOTS[ts]["day"]
        start = TIMESLOTS[ts]["start"]

        timetable[div][day][start] = f"<b>{sub}</b><br>{fac}<br>{room}"

    slot_times = sorted(
        {(v["start"], v["end"]) for v in TIMESLOTS.values()}
    )

    days = ["Monday","Tuesday","Wednesday","Thursday","Friday"]

    return render_template_string(TIMETABLE_HTML,
        timetable=timetable,
        divisions=DIVISIONS,
        slot_times=slot_times,
        days=days)

@app.route("/download_csv")
def download():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Division","Day","Start","End","Subject","Faculty","Room"])

    for lid,(ts,rm) in ASSIGNMENTS.items():
        inst = LESSON_INSTANCES[lid]
        writer.writerow([
            DIVISIONS[inst["division_id"]]["name"],
            TIMESLOTS[ts]["day"],
            TIMESLOTS[ts]["start"],
            TIMESLOTS[ts]["end"],
            SUBJECTS[inst["subject_id"]]["name"],
            FACULTIES[SUBJECTS[inst["subject_id"]]["faculty_id"]],
            ROOMS[rm]["name"]
        ])

    output.seek(0)
    return send_file(io.BytesIO(output.getvalue().encode()),
                     download_name="timetable.csv",
                     as_attachment=True)

if __name__ == "__main__":
    app.run(debug=True)
