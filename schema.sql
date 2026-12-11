    create extension if not exists pgcrypto;

    create table if not exists public.user_preferences (
        user_id uuid primary key references auth.users(id) on delete cascade,
        preferred_unit text not null default 'kg' check (preferred_unit in ('kg','lbs')),
        daily_calorie_goal integer not null default 2200 check (daily_calorie_goal > 0),
        daily_protein_goal integer not null default 150 check (daily_protein_goal > 0),
        default_rest_seconds integer not null default 90 check (default_rest_seconds between 0 and 3600)
    );

    create table if not exists public.workout_sessions (
        id uuid primary key default gen_random_uuid(),
        user_id uuid not null references auth.users(id) on delete cascade,
        session_name text not null default 'Workout',
        session_notes text not null default '',
        started_at timestamptz not null default now(),
        completed_at timestamptz
    );

    create table if not exists public.session_exercises (
        id uuid primary key default gen_random_uuid(),
        session_id uuid not null references public.workout_sessions(id) on delete cascade,
        user_id uuid not null references auth.users(id) on delete cascade,
        exercise_name text not null,
        order_index integer not null default 0,
        metadata_notes text not null default '',
        created_at timestamptz not null default now()
    );

    create table if not exists public.exercise_sets (
        id uuid primary key default gen_random_uuid(),
        session_exercise_id uuid not null references public.session_exercises(id) on delete cascade,
        user_id uuid not null references auth.users(id) on delete cascade,
        set_number integer not null check (set_number > 0),
        weight numeric(6,2) not null default 0 check (weight >= 0),
        unit text not null check (unit in ('kg','lbs')),
        reps integer not null default 0 check (reps >= 0),
        rir integer check (rir between 0 and 10),
        is_warmup boolean not null default false,
        is_completed boolean not null default false,
        created_at timestamptz not null default now()
    );

    create table if not exists public.nutrition_logs (
        id uuid primary key default gen_random_uuid(),
        user_id uuid not null references auth.users(id) on delete cascade,
        food_name text not null,
        calories integer not null check (calories >= 0),
        protein_g numeric(7,2) not null default 0 check (protein_g >= 0),
        carbs_g numeric(7,2) not null default 0 check (carbs_g >= 0),
        fats_g numeric(7,2) not null default 0 check (fats_g >= 0),
        logged_date date not null default current_date,
        created_at timestamptz not null default now()
    );

    create table if not exists public.food_staples (
        id uuid primary key default gen_random_uuid(),
        user_id uuid not null references auth.users(id) on delete cascade,
        food_name text not null,
        calories integer not null check (calories >= 0),
        protein_g numeric(7,2) not null default 0 check (protein_g >= 0),
        carbs_g numeric(7,2) not null default 0 check (carbs_g >= 0),
        fats_g numeric(7,2) not null default 0 check (fats_g >= 0),
        created_at timestamptz not null default now()
    );

    create index if not exists session_user_recent_idx on public.workout_sessions(user_id, completed_at desc);
    create index if not exists exercise_name_normalized_idx on public.session_exercises(user_id, lower(exercise_name));
    create index if not exists exercise_session_order_idx on public.session_exercises(session_id, order_index);
    create index if not exists sets_exercise_number_idx on public.exercise_sets(session_exercise_id, set_number);
    create index if not exists nutrition_user_date_idx on public.nutrition_logs(user_id, logged_date desc);
    create index if not exists staples_user_idx on public.food_staples(user_id);

    alter table public.user_preferences enable row level security;
    alter table public.workout_sessions enable row level security;
    alter table public.session_exercises enable row level security;
    alter table public.exercise_sets enable row level security;
    alter table public.nutrition_logs enable row level security;
    alter table public.food_staples enable row level security;

    drop policy if exists "users manage own preferences" on public.user_preferences;
    create policy "users manage own preferences" on public.user_preferences for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
    drop policy if exists "users manage own workouts" on public.workout_sessions;
    create policy "users manage own workouts" on public.workout_sessions for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
    drop policy if exists "users manage own exercises" on public.session_exercises;
    create policy "users manage own exercises" on public.session_exercises for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
    drop policy if exists "users manage own sets" on public.exercise_sets;
    create policy "users manage own sets" on public.exercise_sets for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
    drop policy if exists "users manage own nutrition" on public.nutrition_logs;
    create policy "users manage own nutrition" on public.nutrition_logs for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
    drop policy if exists "users manage own staples" on public.food_staples;
    create policy "users manage own staples" on public.food_staples for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

    grant usage on schema public to authenticated;
    grant select, insert, update, delete on public.user_preferences, public.workout_sessions,
        public.session_exercises, public.exercise_sets, public.nutrition_logs, public.food_staples
        to authenticated;
