from datetime import date, timedelta

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth import CurrentUser
from app.database import user_connection
from app.models import FoodInput

router = APIRouter()
templates = Jinja2Templates(directory="templates")


def nutrition_data(user_id: str, logged_date: date):
    with user_connection(user_id) as conn:
        totals = conn.execute(
            """select coalesce(sum(calories),0) as calories,coalesce(sum(protein_g),0) as protein,
            coalesce(sum(carbs_g),0) as carbs,coalesce(sum(fats_g),0) as fats
            from nutrition_logs where user_id=%s and logged_date=%s""", (user_id,logged_date),
        ).fetchone()
        logs = conn.execute(
            "select * from nutrition_logs where user_id=%s and logged_date=%s order by created_at desc",
            (user_id,logged_date),
        ).fetchall()
        staples = conn.execute("select * from food_staples where user_id=%s order by food_name", (user_id,)).fetchall()
        prefs = conn.execute("select * from user_preferences where user_id=%s", (user_id,)).fetchone()
        average = conn.execute(
            """select coalesce(sum(day_calories),0)/7.0 as calories,
            coalesce(sum(day_protein),0)/7.0 as protein
            from (select days.day::date as logged_date,
              coalesce(sum(n.calories),0) as day_calories,
              coalesce(sum(n.protein_g),0) as day_protein
            from generate_series(%s::date,%s::date,interval '1 day') as days(day)
            left join nutrition_logs n on n.logged_date=days.day::date and n.user_id=%s
            group by days.day) totals""",
            (logged_date-timedelta(days=6),logged_date,user_id),
        ).fetchone()
    return totals, logs, staples, prefs, average


@router.get("/nutrition", response_class=HTMLResponse)
def nutrition_page(request: Request, user: CurrentUser):
    today = date.today()
    totals, logs, staples, prefs, average = nutrition_data(user["id"], today)
    return templates.TemplateResponse("nutrition.html", {
        "request": request,"user": user,"today": today,"totals": totals,"logs": logs,
        "staples": staples,"prefs": prefs,"average": average,
    })


@router.post("/nutrition/log")
async def add_food(request: Request, user: CurrentUser):
    data = FoodInput.model_validate(await request.json())
    with user_connection(user["id"]) as conn:
        conn.execute(
            """insert into nutrition_logs(user_id,food_name,calories,protein_g,carbs_g,fats_g,logged_date)
            values(%s,%s,%s,%s,%s,%s,%s)""",
            (user["id"],data.food_name,data.calories,data.protein_g,data.carbs_g,data.fats_g,data.logged_date or date.today()),
        )
    return {"ok": True}


@router.post("/nutrition/staples")
def add_staple(user: CurrentUser, food_name: str = Form(...), calories: int = Form(...),
               protein_g: float = Form(...), carbs_g: float = Form(0), fats_g: float = Form(0)):
    data = FoodInput(food_name=food_name,calories=calories,protein_g=protein_g,carbs_g=carbs_g,fats_g=fats_g)
    with user_connection(user["id"]) as conn:
        conn.execute(
            """insert into food_staples(user_id,food_name,calories,protein_g,carbs_g,fats_g)
            values(%s,%s,%s,%s,%s,%s)""",
            (user["id"],data.food_name,data.calories,data.protein_g,data.carbs_g,data.fats_g),
        )
    return RedirectResponse("/nutrition", status_code=303)


@router.post("/nutrition/staples/{staple_id}/add")
def add_staple_log(staple_id: str, user: CurrentUser):
    with user_connection(user["id"]) as conn:
        row = conn.execute("select * from food_staples where id=%s and user_id=%s", (staple_id,user["id"])).fetchone()
        if not row:
            raise HTTPException(404,"Staple not found")
        conn.execute(
            """insert into nutrition_logs(user_id,food_name,calories,protein_g,carbs_g,fats_g,logged_date)
            values(%s,%s,%s,%s,%s,%s,%s)""",
            (user["id"],row["food_name"],row["calories"],row["protein_g"],row["carbs_g"],row["fats_g"],date.today()),
        )
    return RedirectResponse("/nutrition",status_code=303)


@router.post("/nutrition/copy-yesterday")
def copy_yesterday(user: CurrentUser):
    with user_connection(user["id"]) as conn:
        conn.execute(
            """insert into nutrition_logs(user_id,food_name,calories,protein_g,carbs_g,fats_g,logged_date)
            select user_id,food_name,calories,protein_g,carbs_g,fats_g,%s from nutrition_logs
            where user_id=%s and logged_date=%s""", (date.today(),user["id"],date.today()-timedelta(days=1)),
        )
    return RedirectResponse("/nutrition",status_code=303)
