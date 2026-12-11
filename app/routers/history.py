from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.auth import CurrentUser
from app.database import user_connection
from app.models import convert_weight, estimate_one_rep_max

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/history", response_class=HTMLResponse)
def history_page(request: Request, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        prefs = conn.execute("select * from user_preferences where user_id=%s", (user["id"],)).fetchone()
        exercises = conn.execute(
            """select lower(exercise_name) as key, min(exercise_name) as exercise_name,
            max(s.completed_at) as last_done, count(distinct e.id) as sessions
            from session_exercises e join workout_sessions s on s.id=e.session_id
            where e.user_id=%s and s.completed_at is not null group by lower(exercise_name)
            order by last_done desc""", (user["id"],),
        ).fetchall()
    return templates.TemplateResponse("history.html", {
        "request": request,"user": user,"prefs": prefs,"exercises": exercises,
    })


@router.get("/history/{exercise_name}", response_class=HTMLResponse)
def exercise_history(request: Request, exercise_name: str, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        prefs = conn.execute("select preferred_unit from user_preferences where user_id=%s", (user["id"],)).fetchone()
        unit = prefs["preferred_unit"] if prefs else "kg"
        rows = conn.execute(
            """select s.session_name,s.completed_at,e.exercise_name,x.set_number,x.weight,x.unit,x.reps,x.is_warmup
            from session_exercises e join workout_sessions s on s.id=e.session_id
            join exercise_sets x on x.session_exercise_id=e.id
            where e.user_id=%s and lower(e.exercise_name)=lower(%s) and s.completed_at is not null
            order by s.completed_at desc,x.set_number""", (user["id"],exercise_name),
        ).fetchall()
        progression = conn.execute(
            """select s.id,s.session_name,s.completed_at,
            coalesce(sum(case when x.unit=%s then x.weight else
              case when %s='kg' then x.weight/2.20462 else x.weight*2.20462 end end * x.reps)
              filter (where x.is_warmup=false),0) as volume
            from session_exercises e join workout_sessions s on s.id=e.session_id
            join exercise_sets x on x.session_exercise_id=e.id
            where e.user_id=%s and lower(e.exercise_name)=lower(%s) and s.completed_at is not null
            group by s.id order by s.completed_at desc""",
            (unit,unit,user["id"],exercise_name),
        ).fetchall()
    if not rows:
        raise HTTPException(404, "No completed sets found for this exercise")
    rows = [
        {**row, "weight": convert_weight(float(row["weight"]), row["unit"], unit), "unit": unit}
        for row in rows
    ]
    work_rows = [row for row in rows if not row["is_warmup"]] or rows
    max_weight = max(row["weight"] for row in work_rows)
    best_1rm = max(estimate_one_rep_max(row["weight"], row["reps"]) for row in work_rows)
    volume = sum(row["weight"] * row["reps"] for row in work_rows)
    return templates.TemplateResponse("history.html", {
        "request": request, "user": user, "prefs": prefs, "selected": exercise_name,
        "rows": rows, "progression": progression, "max_weight": max_weight,
        "best_1rm": best_1rm, "volume": volume, "unit": unit,
    })
