from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth import CurrentUser
from app.database import user_connection
from app.models import SetInput, convert_weight

router = APIRouter()
templates = Jinja2Templates(directory="templates")
COMMON_EXERCISES = [
    "Incline Dumbbell Press", "Barbell Bench Press", "Pull-Ups", "Lateral Raises",
    "Squat", "Romanian Deadlift", "Cable Row", "Overhead Press", "Lat Pulldown",
    "Dumbbell Curl", "Triceps Pushdown", "Leg Press",
]


@router.post("/workouts/start")
def start_workout(user: CurrentUser, session_name: str = Form("Workout"), template_id: UUID | None = Form(None)):
    name = session_name.strip()[:120] or "Workout"
    with user_connection(user["id"]) as conn:
        row = conn.execute(
            "insert into workout_sessions(user_id, session_name, started_at) values (%s,%s,%s) returning id",
            (user["id"], name, datetime.now(timezone.utc)),
        ).fetchone()
        if template_id:
            source = conn.execute(
                "select id from workout_sessions where id=%s and user_id=%s and completed_at is not null",
                (template_id,user["id"]),
            ).fetchone()
            if source:
                conn.execute(
                    """insert into session_exercises(session_id,user_id,exercise_name,order_index,metadata_notes)
                    select %s,user_id,exercise_name,order_index,metadata_notes from session_exercises
                    where session_id=%s and user_id=%s""",
                    (row["id"],template_id,user["id"]),
                )
                conn.execute(
                    """insert into exercise_sets(session_exercise_id,user_id,set_number,weight,unit,reps,rir,is_warmup)
                    select target.id,s.user_id,s.set_number,s.weight,s.unit,s.reps,s.rir,s.is_warmup
                    from exercise_sets s join session_exercises source on source.id=s.session_exercise_id
                    join session_exercises target on target.session_id=%s
                      and target.user_id=source.user_id and target.exercise_name=source.exercise_name
                      and target.order_index=source.order_index
                    where source.session_id=%s and source.user_id=%s""",
                    (row["id"],template_id,user["id"]),
                )
    return RedirectResponse(f"/workouts/{row['id']}", status_code=303)


@router.get("/workouts/{session_id}", response_class=HTMLResponse)
def session_page(request: Request, session_id: UUID, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        session = conn.execute(
            "select * from workout_sessions where id=%s and user_id=%s", (session_id, user["id"])
        ).fetchone()
        if not session:
            raise HTTPException(404, "Workout not found")
        exercises = conn.execute(
            """select e.*, coalesce(json_agg(json_build_object(
                'id', s.id, 'set_number', s.set_number, 'weight', s.weight,
                'unit', s.unit, 'reps', s.reps, 'rir', s.rir, 'is_warmup', s.is_warmup,
                'is_completed', s.is_completed
            ) order by s.set_number) filter (where s.id is not null), '[]') as sets
            from session_exercises e left join exercise_sets s on s.session_exercise_id=e.id
            where e.session_id=%s and e.user_id=%s group by e.id order by e.order_index""",
            (session_id, user["id"]),
        ).fetchall()
        prefs = conn.execute("select * from user_preferences where user_id=%s", (user["id"],)).fetchone()
        volume = conn.execute(
            """select coalesce(sum(case when x.unit=%s then x.weight else
                case when %s='kg' then x.weight/2.20462 else x.weight*2.20462 end end * x.reps),0) as total
            from exercise_sets x join session_exercises e on e.id=x.session_exercise_id
            where e.session_id=%s and x.user_id=%s""",
            (prefs["preferred_unit"] if prefs else "kg",prefs["preferred_unit"] if prefs else "kg",session_id,user["id"]),
        ).fetchone()["total"]
    exercises = [
        {**exercise, "ghost": last_sets(user["id"], exercise["exercise_name"])}
        for exercise in exercises
    ]
    return templates.TemplateResponse("session.html", {
        "request": request, "user": user, "session": session, "exercises": exercises,
        "common_exercises": COMMON_EXERCISES,"prefs": prefs,"session_volume": round(float(volume),1),
        "plate_count": min(5,int(float(volume)//500)),
    })


@router.post("/workouts/{session_id}/exercises", response_class=HTMLResponse)
def add_exercise(request: Request, session_id: UUID, user: CurrentUser, exercise_name: str = Form(...)):
    name = " ".join(exercise_name.split())[:120]
    if not name:
        raise HTTPException(422, "Exercise name is required")
    with user_connection(user["id"]) as conn:
        session = conn.execute(
            "select id from workout_sessions where id=%s and user_id=%s and completed_at is null",
            (session_id, user["id"]),
        ).fetchone()
        if not session:
            raise HTTPException(404, "Active workout not found")
        order_index = conn.execute(
            "select coalesce(max(order_index),0)+1 as n from session_exercises where session_id=%s",
            (session_id,),
        ).fetchone()["n"]
        exercise = conn.execute(
            """insert into session_exercises(session_id,user_id,exercise_name,order_index)
            values(%s,%s,%s,%s) returning *""",
            (session_id, user["id"], name, order_index),
        ).fetchone()
    return templates.TemplateResponse("partials/exercise_card.html", {
        "request": request, "exercise": {**exercise, "sets": [], "ghost": last_sets(user["id"], name)},
        "session": {"id": session_id}, "user": user, "common_exercises": COMMON_EXERCISES,
    })


def last_sets(user_id: str, exercise_name: str):
    with user_connection(user_id) as conn:
        previous = conn.execute(
            """select s.id as session_id, s.completed_at, e.id as exercise_id
            from session_exercises e join workout_sessions s on s.id=e.session_id
            join exercise_sets x on x.session_exercise_id=e.id
            where e.user_id=%s and lower(e.exercise_name)=lower(%s) and s.completed_at is not null
            group by s.id,s.completed_at,e.id
            order by s.completed_at desc limit 1""", (user_id, exercise_name),
        ).fetchone()
        if not previous:
            return None
        rows = conn.execute(
            """select set_number,weight,unit,reps,rir,is_warmup from exercise_sets
            where session_exercise_id=%s order by set_number""",
            (previous["exercise_id"],),
        ).fetchall()
        prefs = conn.execute("select preferred_unit from user_preferences where user_id=%s", (user_id,)).fetchone()
        unit = prefs["preferred_unit"] if prefs else "kg"
        return {
            "date": previous["completed_at"],
            "sets": [
                {**row, "weight": convert_weight(float(row["weight"]), row["unit"], unit), "unit": unit}
                for row in rows
            ],
        }


@router.post("/exercises/{exercise_id}/sets", response_class=HTMLResponse)
def add_set(request: Request, exercise_id: UUID, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        exercise = conn.execute(
            """select e.*, s.id as workout_id from session_exercises e
            join workout_sessions s on s.id=e.session_id where e.id=%s and e.user_id=%s
            and s.completed_at is null""", (exercise_id, user["id"]),
        ).fetchone()
        if not exercise:
            raise HTTPException(404, "Exercise not found")
        previous = conn.execute(
            "select weight,unit,reps,rir,is_warmup from exercise_sets where session_exercise_id=%s order by set_number desc limit 1",
            (exercise_id,),
        ).fetchone()
        number = conn.execute(
            "select coalesce(max(set_number),0)+1 as n from exercise_sets where session_exercise_id=%s",
            (exercise_id,),
        ).fetchone()["n"]
        pref = conn.execute("select preferred_unit from user_preferences where user_id=%s", (user["id"],)).fetchone()
        unit = pref["preferred_unit"] if pref else "kg"
        weight = convert_weight(float(previous["weight"]), previous["unit"], unit) if previous else 0
        reps = previous["reps"] if previous else 8
        row = conn.execute(
            """insert into exercise_sets(session_exercise_id,user_id,set_number,weight,unit,reps,rir,is_warmup)
            values(%s,%s,%s,%s,%s,%s,%s,%s) returning *""",
            (exercise_id,user["id"],number,weight,unit,reps,previous["rir"] if previous else None,previous["is_warmup"] if previous else False),
        ).fetchone()
    return templates.TemplateResponse("partials/set_row.html", {"request": request, "set": row, "exercise": exercise, "user": user})


@router.post("/sets/{set_id}/update")
async def update_set(set_id: UUID, user: CurrentUser, request: Request):
    data = SetInput.model_validate(await request.json())
    with user_connection(user["id"]) as conn:
        row = conn.execute(
            """update exercise_sets set weight=%s,unit=%s,reps=%s,rir=%s,is_warmup=%s
            where id=%s and user_id=%s and exists (
              select 1 from session_exercises e join workout_sessions w on w.id=e.session_id
              where e.id=exercise_sets.session_exercise_id and w.completed_at is null
            ) returning id""",
            (data.weight,data.unit,data.reps,data.rir,data.is_warmup,set_id,user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Set not found")
    return {"ok": True}


@router.post("/sets/{set_id}/complete", response_class=HTMLResponse)
def complete_set(request: Request, set_id: UUID, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        row = conn.execute(
            """update exercise_sets set is_completed=not is_completed where id=%s and user_id=%s
            and exists (select 1 from session_exercises e join workout_sessions w on w.id=e.session_id
              where e.id=exercise_sets.session_exercise_id and w.completed_at is null)
            returning *, (select default_rest_seconds from user_preferences where user_id=%s) as rest_seconds""",
            (set_id,user["id"],user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Set not found")
    return templates.TemplateResponse("partials/set_row.html", {
        "request": request, "set": row, "exercise": {"id": "updated"}, "user": user,
    }, headers={"X-Rest-Seconds": str(row.get("rest_seconds") or 90) if row["is_completed"] else "0"})


@router.delete("/sets/{set_id}", response_class=HTMLResponse)
def delete_set(request: Request, set_id: UUID, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        row = conn.execute(
            "delete from exercise_sets where id=%s and user_id=%s returning session_exercise_id",
            (set_id,user["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Set not found")
        exercise = conn.execute(
            """select e.id from session_exercises e join workout_sessions w on w.id=e.session_id
            where e.id=%s and e.user_id=%s and w.completed_at is null""",
            (row["session_exercise_id"],user["id"]),
        ).fetchone()
        if not exercise:
            raise HTTPException(404, "Active exercise not found")
        conn.execute(
            """with ordered as (
                select id,row_number() over(order by set_number,created_at) as new_number
                from exercise_sets where session_exercise_id=%s
            )
            update exercise_sets s set set_number=o.new_number
            from ordered o where s.id=o.id""",
            (row["session_exercise_id"],),
        )
        rows = conn.execute(
            "select * from exercise_sets where session_exercise_id=%s order by set_number",
            (row["session_exercise_id"],),
        ).fetchall()
    return templates.TemplateResponse("partials/set_rows.html", {
        "request": request,"sets": rows,"exercise": {"id": exercise["id"]},"user": user,
    })


@router.delete("/exercises/{exercise_id}", status_code=204)
def delete_exercise(exercise_id: UUID, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        conn.execute(
            """delete from session_exercises e where id=%s and user_id=%s and exists (
                select 1 from workout_sessions w where w.id=e.session_id and w.completed_at is null
            )""", (exercise_id,user["id"]),
        )


@router.post("/exercises/{exercise_id}/metadata", status_code=204)
def update_metadata(exercise_id: UUID, user: CurrentUser, metadata_notes: str = Form("")):
    with user_connection(user["id"]) as conn:
        row = conn.execute(
            """update session_exercises set metadata_notes=%s
            where id=%s and user_id=%s and exists (
              select 1 from workout_sessions w where w.id=session_exercises.session_id and w.completed_at is null
            ) returning id""",
            (metadata_notes.strip()[:300],exercise_id,user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Exercise not found")


@router.post("/workouts/{session_id}/complete")
def complete_workout(session_id: UUID, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        row = conn.execute(
            """update workout_sessions set completed_at=%s where id=%s and user_id=%s
            and completed_at is null returning id""",
            (datetime.now(timezone.utc),session_id,user["id"]),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Active workout not found")
    return RedirectResponse("/history", status_code=303)
