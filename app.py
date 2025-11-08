from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy

# --- 1. SETUP THE APP AND DATABASE ---
app = Flask(__name__)
# Configure the SQLite database (a simple file-based database)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///timetable.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)


# --- 2. DEFINE THE DATABASE STRUCTURE (MODELS) ---
# Basic Teacher and Section models
class Teacher(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)


class Section(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)


# A simple table to hold ANY scheduled event
class Schedule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    teacher_id = db.Column(
        db.Integer, db.ForeignKey("teacher.id"), nullable=False
    )  # **Changed to NOT NULL**
    section_id = db.Column(
        db.Integer, db.ForeignKey("section.id"), nullable=False
    )  # **Changed to NOT NULL**
    day = db.Column(db.String(10), nullable=False)  # e.g., 'Monday'
    start_time = db.Column(db.String(10), nullable=False)  # e.g., '10:00'
    end_time = db.Column(db.String(10), nullable=False)  # e.g., '11:00'
    subject = db.Column(
        db.String(50), nullable=False
    )  # e.g., 'Math', 'Science', 'Buffer'
    event_type = db.Column(db.String(20), nullable=False)  # 'Regular', 'Buffer'

    # Add relationships for easy lookup (Optional but helpful)
    teacher = db.relationship("Teacher", backref="schedule_entries")
    section = db.relationship("Section", backref="schedule_entries")


# --- 3. BASIC ROUTES (WEB PAGES) ---


@app.route("/")
def index():
    # This route will show the main dashboard
    teachers = Teacher.query.all()
    sections = Section.query.all()
    return render_template("index.html", teachers=teachers, sections=sections)


# Initialization will be performed at the module end (after routes are defined)
# to ensure all routes are registered before the app is started.


@app.route('/check_availability', methods=['POST'])
def check_availability():
    """Validate form data, check conflicts, and book the slot if it's free."""
    # 1) Extract and normalize form inputs
    teacher_id_raw = request.form.get('teacher_id')
    section_id_raw = request.form.get('section_id')
    day = (request.form.get('day') or '').strip()
    start_time = (request.form.get('start_time') or '').strip()
    end_time = (request.form.get('end_time') or '').strip()
    subject = (request.form.get('subject') or 'Class').strip()

    # Coerce ids to int when possible
    try:
        teacher_id = int(teacher_id_raw) if teacher_id_raw is not None else None
    except ValueError:
        teacher_id = None
    try:
        section_id = int(section_id_raw) if section_id_raw is not None else None
    except ValueError:
        section_id = None

    # 2) Basic validation
    errors = []
    if not teacher_id:
        errors.append('Invalid or missing teacher_id')
    if not section_id:
        errors.append('Invalid or missing section_id')
    if not day:
        errors.append('Missing day')
    if not start_time or not end_time:
        errors.append('Missing start or end time')

    # Ensure times are in HH:MM format (00-23):(00/15/30/45); relax as needed
    def valid_hhmm(t: str) -> bool:
        try:
            h, m = t.split(':')
            h, m = int(h), int(m)
            return 0 <= h <= 23 and 0 <= m <= 59 and len(t) == 5
        except Exception:
            return False

    if not valid_hhmm(start_time) or not valid_hhmm(end_time):
        errors.append('Invalid time format; expected HH:MM')
    elif end_time <= start_time:  # lexicographic works if HH:MM zero-padded
        errors.append('End time must be after start time')

    teacher = Teacher.query.get(teacher_id) if teacher_id else None
    section = Section.query.get(section_id) if section_id else None
    if teacher is None:
        errors.append('Teacher not found')
    if section is None:
        errors.append('Section not found')

    if errors:
        return redirect(url_for(
            'show_result',
            status='error',
            error='; '.join(errors),
            teacher_id=teacher_id_raw or '',
            section_id=section_id_raw or '',
            day=day,
            start=start_time,
            end=end_time,
            subject=subject,
        ))

    # 3) Conflict checks (overlap): existing.start < end AND existing.end > start
    section_conflict = (
        Schedule.query
        .filter_by(section_id=section_id, day=day)
        .filter(Schedule.start_time < end_time, Schedule.end_time > start_time)
        .first()
    )
    teacher_conflict = (
        Schedule.query
        .filter_by(teacher_id=teacher_id, day=day)
        .filter(Schedule.start_time < end_time, Schedule.end_time > start_time)
        .first()
    )

    is_available = not section_conflict and not teacher_conflict

    teacher_name = teacher.name
    section_name = section.name

    # 4) If available, book the slot; otherwise craft a conflict message
    if is_available:
        new_entry = Schedule(
            teacher_id=teacher_id,
            section_id=section_id,
            day=day,
            start_time=start_time,
            end_time=end_time,
            subject=subject,
            event_type='Regular',
        )
        db.session.add(new_entry)
        db.session.commit()

        return redirect(url_for(
            'show_result',
            status='success',
            message='Slot booked successfully',
            booking_id=new_entry.id,
            day=day,
            start=start_time,
            end=end_time,
            teacher_id=teacher_id,
            section_id=section_id,
            teacher_name=teacher_name,
            section_name=section_name,
            subject=subject,
        ))

    # Conflict path
    if section_conflict:
        conflict_text = (
            f"Section {section_name} is busy with '{section_conflict.subject}' "
            f"from {section_conflict.start_time} to {section_conflict.end_time}."
        )
    else:
        conflict_text = (
            f"Teacher {teacher_name} is busy with '{teacher_conflict.subject}' "
            f"from {teacher_conflict.start_time} to {teacher_conflict.end_time}."
        )

    # URL-encode conflict text for safe redirect
    import urllib.parse
    conflict_text_enc = urllib.parse.quote_plus(conflict_text)

    return redirect(url_for(
        'show_result',
        status='conflict',
        conflict_type=conflict_text_enc,
        day=day,
        start=start_time,
        end=end_time,
        teacher_id=teacher_id,
        section_id=section_id,
        teacher_name=teacher_name,
        section_name=section_name,
        subject=subject,
    ))

# ----------------------------------------------------------------------
# You MUST also update show_result to decode the conflict_type
# ----------------------------------------------------------------------

@app.route('/show_result')
def show_result():
    import urllib.parse
    # ... (getting other request.args.get() variables) ...
    conflict_type = request.args.get('conflict_type')

    # DECODE the conflict type from the URL
    if conflict_type:
        conflict_type = urllib.parse.unquote_plus(conflict_type)

    # ... (rest of your show_result function) ...
    # Gather values from args safely
    status = request.args.get('status', '')
    message = request.args.get('message', '')
    error = request.args.get('error', '')
    day = request.args.get('day', '')
    start = request.args.get('start', '')
    end = request.args.get('end', '')
    subject = request.args.get('subject', '')
    teacher_id = request.args.get('teacher_id', type=int)
    section_id = request.args.get('section_id', type=int)

    # Add teacher_name and section_name from args or DB fallback
    teacher_name = request.args.get('teacher_name')
    if not teacher_name and teacher_id:
        t = Teacher.query.get(teacher_id)
        teacher_name = t.name if t else ''

    section_name = request.args.get('section_name')
    if not section_name and section_id:
        s = Section.query.get(section_id)
        section_name = s.name if s else ''

    # ... (return render_template) ...
    return render_template(
        'result.html',
        status=status,
        message=message,
        error=error,
        conflict_type=conflict_type,
        day=day,
        start=start,
        end=end,
        subject=subject,
        teacher_id=teacher_id,
        section_id=section_id,
        teacher_name=teacher_name,
        section_name=section_name,
    )


# --- 6. TIMETABLE VIEW ROUTES ---

@app.route('/timetable/<view_type>')
def timetable_view(view_type):
    # Get list of all teachers and sections for dropdowns
    teachers = Teacher.query.all()
    sections = Section.query.all()

    current_entity = None

    # Define all days and time slots for the grid
    DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    TIME_SLOTS = {
        "09:00": "10:00",
        "10:00": "11:00",
        "11:00": "12:00",
        "12:00": "13:00",
        "13:00": "14:00",
        "14:00": "15:00",
        "15:00": "16:00",
    }

    # Initialize the grid structure: Grid[Time][Day] = Data
    timetable_grid = {time: {day: None for day in DAYS} for time in TIME_SLOTS.keys()}

    # Get the selected Teacher or Section ID from the URL and coerce to int
    entity_id = request.args.get('id', type=int)

    # Default selection if none provided
    if view_type == 'teacher' and not entity_id and teachers:
        entity_id = teachers[0].id
    if view_type == 'section' and not entity_id and sections:
        entity_id = sections[0].id

    if view_type == 'teacher' and entity_id:
        current_entity = Teacher.query.get(entity_id)
        schedule_list = Schedule.query.filter_by(teacher_id=entity_id).all()
    elif view_type == 'section' and entity_id:
        current_entity = Section.query.get(entity_id)
        schedule_list = Schedule.query.filter_by(section_id=entity_id).all()
    else:
        schedule_list = []  # No schedule if no entity is selected

    # Populate the Grid
    def to_minutes(hhmm: str) -> int:
        h, m = hhmm.split(":")
        return int(h) * 60 + int(m)

    def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
        # Returns True if [a_start, a_end) intersects [b_start, b_end)
        return not (a_end <= b_start or a_start >= b_end)

    for entry in schedule_list:
        entry_start = to_minutes(entry.start_time)
        entry_end = to_minutes(entry.end_time)
        # Fill every covered session for the entry's day
        for slot_start, slot_end in TIME_SLOTS.items():
            s = to_minutes(slot_start)
            e = to_minutes(slot_end)
            if overlaps(s, e, entry_start, entry_end) and entry.day in DAYS:
                timetable_grid[slot_start][entry.day] = entry

    return render_template(
        'timetable.html',
        view_type=view_type,
        teachers=teachers,
        sections=sections,
        current_entity=current_entity,
        DAYS=DAYS,
        TIME_SLOTS=TIME_SLOTS,
        timetable_grid=timetable_grid,
    )


# --- 4. INITIALIZATION (UPDATED FULL TIMETABLE WITH BUFFERS) ---

if __name__ == "__main__":
    with app.app_context():
        # This creates the database file and all tables.
        # Ensure you have deleted the old 'timetable.db' file before running this!
        db.create_all()

        # --- ADD INITIAL TEST DATA (Run this block ONLY ONCE) ---
        if not Teacher.query.first():

            # 1. Add 5 Teachers
            db.session.add_all(
                [
                    Teacher(name="Mr. Ram (Math)"),  # ID 1
                    Teacher(name="Ms. Bhavesh (Science)"),  # ID 2
                    Teacher(name="Dr. Chandu (History)"),  # ID 3
                    Teacher(name="Ms. Deepak (English)"),  # ID 4
                    Teacher(name="Mr. Eshwar (PE)"),  # ID 5
                ]
            )

            # 2. Add 5 Sections
            db.session.add_all(
                [
                    Section(name="6th Grade"),  # ID 1
                    Section(name="7th Grade"),  # ID 2
                    Section(name="8th Grade"),  # ID 3
                    Section(name="9th Grade"),  # ID 4
                    Section(name="10th Grade"),  # ID 5
                ]
            )

            db.session.commit()

            # 3. Define the Full Timetable Data (Regular Classes + Explicit Buffers)
            # Format: (T_ID, S_ID, Day, Start_Time, End_Time, Subject, Type)

            schedule_data = [
                # --- EXPLICIT BUFFER SLOTS (LUNCH/MEETINGS) ---
                # **Teacher Meeting** (Mr. A, B, C are busy) - Friday 13:00 to 14:00
                (1, 1, "Friday", "13:00", "14:00", "Teacher Meeting", "Teacher Buffer"),
                (2, 2, "Friday", "13:00", "14:00", "Teacher Meeting", "Teacher Buffer"),
                (3, 3, "Friday", "13:00", "14:00", "Teacher Meeting", "Teacher Buffer"),
                # **Lunch Break** (All sections are busy) - Tuesday 13:00 to 14:00
                (1, 1, "Tuesday", "13:00", "14:00", "Lunch Break", "Section Buffer"),
                (1, 2, "Tuesday", "13:00", "14:00", "Lunch Break", "Section Buffer"),
                (1, 3, "Tuesday", "13:00", "14:00", "Lunch Break", "Section Buffer"),
                (1, 4, "Tuesday", "13:00", "14:00", "Lunch Break", "Section Buffer"),
                (1, 5, "Tuesday", "13:00", "14:00", "Lunch Break", "Section Buffer"),
                # --- REGULAR CLASSES (Copied from previous step) ---
                # --- MONDAY ---
                # 6th Grade (ID 1): Busy 9-11 and 14-15
                (1, 1, "Monday", "09:00", "10:00", "Math", "Regular"),
                (2, 1, "Monday", "10:00", "11:00", "Science", "Regular"),
                (
                    3,
                    1,
                    "Monday",
                    "14:00",
                    "15:00",
                    "History",
                    "Regular",
                ),  # Afternoon Class
                # 7th Grade (ID 2): Busy 10-12
                (4, 2, "Monday", "10:00", "11:00", "English", "Regular"),
                (5, 2, "Monday", "11:00", "12:00", "PE", "Regular"),
                # 8th Grade (ID 3): Busy 9-10 and 12-13
                (3, 3, "Monday", "09:00", "10:00", "History", "Regular"),
                (1, 3, "Monday", "12:00", "13:00", "Math", "Regular"),
                # 9th Grade (ID 4): FREE 9-10 & 11-12
                (2, 4, "Monday", "10:00", "11:00", "Science", "Regular"),
                (4, 4, "Monday", "12:00", "13:00", "English", "Regular"),
                # 10th Grade (ID 5): Busy 10-11 and 15-16
                (5, 5, "Monday", "10:00", "11:00", "PE", "Regular"),
                (
                    1,
                    5,
                    "Monday",
                    "15:00",
                    "16:00",
                    "Math",
                    "Regular",
                ),  # Afternoon Class
                # --- TUESDAY ---
                # 6th Grade (ID 1): Busy 9-10 and 12-13
                (3, 1, "Tuesday", "09:00", "10:00", "History", "Regular"),
                (4, 1, "Tuesday", "12:00", "13:00", "English", "Regular"),
                # 7th Grade (ID 2): Busy 9-10 and 11-12 and 14-15
                (1, 2, "Tuesday", "09:00", "10:00", "Math", "Regular"),
                (2, 2, "Tuesday", "11:00", "12:00", "Science", "Regular"),
                (5, 2, "Tuesday", "14:00", "15:00", "PE", "Regular"),
                # 8th Grade (ID 3): Busy 10-11
                (4, 3, "Tuesday", "10:00", "11:00", "English", "Regular"),
                # 9th Grade (ID 4): Busy 9-10 and 11-12
                (5, 4, "Tuesday", "09:00", "10:00", "PE", "Regular"),
                (3, 4, "Tuesday", "11:00", "12:00", "History", "Regular"),
                # 10th Grade (ID 5): Busy 10-11 and 12-13
                (2, 5, "Tuesday", "10:00", "11:00", "Science", "Regular"),
                (1, 5, "Tuesday", "12:00", "13:00", "Math", "Regular"),
                # --- WEDNESDAY ---
                (1, 1, "Wednesday", "09:00", "10:00", "Math", "Regular"),  # 6th Gr.
                (2, 2, "Wednesday", "10:00", "11:00", "Science", "Regular"),  # 7th Gr.
                (3, 3, "Wednesday", "11:00", "12:00", "History", "Regular"),  # 8th Gr.
                (4, 4, "Wednesday", "12:00", "13:00", "English", "Regular"),  # 9th Gr.
                (5, 5, "Wednesday", "10:00", "11:00", "PE", "Regular"),  # 10th Gr.
                (
                    4,
                    5,
                    "Wednesday",
                    "14:00",
                    "16:00",
                    "English Seminar",
                    "Regular",
                ),  # 10th Gr. Long event
                # --- THURSDAY ---
                # All sections busy 11:00-12:00 (Universal conflict test)
                (1, 1, "Thursday", "11:00", "12:00", "Math", "Regular"),
                (2, 2, "Thursday", "11:00", "12:00", "Science", "Regular"),
                (3, 3, "Thursday", "11:00", "12:00", "History", "Regular"),
                (4, 4, "Thursday", "11:00", "12:00", "English", "Regular"),
                (5, 5, "Thursday", "11:00", "12:00", "PE", "Regular"),
                # --- FRIDAY ---
                # 7th Grade (ID 2) is busy all day
                (1, 2, "Friday", "09:00", "11:00", "Math Intensive", "Regular"),
                (
                    5,
                    2,
                    "Friday",
                    "14:00",
                    "15:00",
                    "PE",
                    "Regular",
                ),  # Note: Teacher Mr. E is NOT in the meeting
                # --- SATURDAY ---
                (1, 1, "Saturday", "09:00", "10:00", "Math Club", "Regular"),
                (2, 3, "Saturday", "10:00", "11:00", "Science Prep", "Regular"),
                (4, 5, "Saturday", "11:00", "12:00", "English Quiz", "Regular"),
            ]

            for t_id, s_id, day, start, end, subject, event_type in schedule_data:
                # IMPORTANT: If the event type is a 'Buffer' (like Lunch/Meeting),
                # we must ensure that the teacher_id and section_id are valid IDs
                # (since the database does not allow NULL values now).
                db.session.add(
                    Schedule(
                        # If it's a Section Buffer (like Lunch), we use T_ID 1 as placeholder.
                        # If it's a Teacher Buffer (like Meeting), we use S_ID 1 as placeholder.
                        teacher_id=t_id,
                        section_id=s_id,
                        day=day,
                        start_time=start,
                        end_time=end,
                        subject=subject,
                        event_type=event_type,
                    )
                )

            db.session.commit()
        # --------------------------------------------------------

    app.run()
