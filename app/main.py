from contextlib import asynccontextmanager
from fastapi import FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.auth import current_user, supabase_auth
from app.config import get_settings
from app.database import close_pool, open_pool, user_connection
from app.routers import history, nutrition, workouts


@asynccontextmanager
async def lifespan(_: FastAPI):
    open_pool()
    yield
    close_pool()


app = FastAPI(title="Tracky", description="Workout and nutrition tracking", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")
app.include_router(workouts.router)
app.include_router(history.router)
app.include_router(nutrition.router)


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, response: Response):
    try:
        user = await current_user(request,response)
    except HTTPException:
        return RedirectResponse("/login", status_code=303)
    with user_connection(user["id"]) as conn:
        active = conn.execute(
            "select id,session_name,started_at from workout_sessions where user_id=%s and completed_at is null order by started_at desc limit 1",
            (user["id"],),
        ).fetchone()
        recent = conn.execute(
            "select id,session_name,completed_at from workout_sessions where user_id=%s and completed_at is not null order by completed_at desc limit 5",
            (user["id"],),
        ).fetchall()
        prefs = conn.execute("select * from user_preferences where user_id=%s", (user["id"],)).fetchone()
    return templates.TemplateResponse("dashboard.html", {
        "request": request,"user": user,"active": active,"recent": recent,"prefs": prefs,
    })


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None, "mode": "login"})


@app.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None, "mode": "signup"})


@app.post("/auth/login")
async def login(request: Request, email: str = Form(...), password: str = Form(...)):
    try:
        result = await supabase_auth("token?grant_type=password", {"email": email, "password": password})
        token = result["access_token"]
        response = RedirectResponse("/", status_code=303)
        response.set_cookie("tracky_session", token, httponly=True, secure=get_settings().secure_cookies,
                            samesite="lax", max_age=int(result.get("expires_in",3600)), path="/")
        if result.get("refresh_token"):
            response.set_cookie("tracky_refresh", result["refresh_token"], httponly=True,
                                secure=get_settings().secure_cookies, samesite="lax",
                                max_age=60 * 60 * 24 * 30, path="/")
        return response
    except (ValueError, KeyError) as exc:
        return templates.TemplateResponse("login.html", {"request": request,"error": str(exc),"mode": "login"}, status_code=400)


@app.post("/auth/signup")
async def signup(request: Request, email: str = Form(...), password: str = Form(...)):
    try:
        result = await supabase_auth("signup", {"email": email,"password": password})
        token = result.get("access_token")
        if not token:
            return templates.TemplateResponse("login.html", {
                "request": request,"error": "Check your email to confirm your account, then sign in.","mode": "login",
            }, status_code=200)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie("tracky_session",token,httponly=True,secure=get_settings().secure_cookies,
                            samesite="lax",max_age=int(result.get("expires_in",3600)),path="/")
        if result.get("refresh_token"):
            response.set_cookie("tracky_refresh",result["refresh_token"],httponly=True,
                                secure=get_settings().secure_cookies,samesite="lax",
                                max_age=60 * 60 * 24 * 30,path="/")
        return response
    except ValueError as exc:
        return templates.TemplateResponse("login.html", {"request": request,"error": str(exc),"mode": "signup"}, status_code=400)


@app.post("/auth/logout")
async def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie("tracky_session", path="/", httponly=True, samesite="lax")
    response.delete_cookie("tracky_refresh", path="/", httponly=True, samesite="lax")
    return response


@app.post("/settings/unit")
async def set_unit(request: Request, response: Response, unit: str = Form(...)):
    user = await current_user(request,response)
    if unit not in ("kg", "lbs"):
        raise HTTPException(422, "Unit must be kg or lbs")
    with user_connection(user["id"]) as conn:
        conn.execute(
            """insert into user_preferences(user_id,preferred_unit) values(%s,%s)
            on conflict(user_id) do update set preferred_unit=excluded.preferred_unit""",
            (user["id"],unit),
        )
    return RedirectResponse(request.headers.get("referer","/"),status_code=303)


@app.post("/settings/preferences")
async def set_preferences(
    request: Request,
    response: Response,
    daily_calorie_goal: int = Form(..., ge=500, le=10000),
    daily_protein_goal: int = Form(..., ge=20, le=1000),
    default_rest_seconds: int = Form(..., ge=0, le=3600),
):
    user = await current_user(request,response)
    with user_connection(user["id"]) as conn:
        conn.execute(
            """insert into user_preferences(user_id,daily_calorie_goal,daily_protein_goal,default_rest_seconds)
            values(%s,%s,%s,%s) on conflict(user_id) do update set
            daily_calorie_goal=excluded.daily_calorie_goal,
            daily_protein_goal=excluded.daily_protein_goal,
            default_rest_seconds=excluded.default_rest_seconds""",
            (user["id"],daily_calorie_goal,daily_protein_goal,default_rest_seconds),
        )
    return RedirectResponse(request.headers.get("referer","/"),status_code=303)


@app.get("/health")
def health():
    return {"status": "ok"}
