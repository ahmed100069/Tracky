from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class SetInput(BaseModel):
    weight: float = Field(ge=0, le=9999)
    unit: Literal["kg", "lbs"]
    reps: int = Field(ge=0, le=999)
    rir: int | None = Field(default=None, ge=0, le=10)
    is_warmup: bool = False


class FoodInput(BaseModel):
    food_name: str = Field(min_length=1, max_length=160)
    calories: int = Field(ge=0, le=20000)
    protein_g: float = Field(ge=0, le=2000)
    carbs_g: float = Field(default=0, ge=0, le=2000)
    fats_g: float = Field(default=0, ge=0, le=2000)
    logged_date: date | None = None


def convert_weight(value: float, source: str, target: str) -> float:
    if source == target:
        return round(value, 2)
    if source == "kg" and target == "lbs":
        return round(value * 2.20462, 2)
    if source == "lbs" and target == "kg":
        return round(value / 2.20462, 2)
    raise ValueError("Unit must be 'kg' or 'lbs'")


def estimate_one_rep_max(weight: float, reps: int) -> float:
    return round(weight * (1 + reps / 30), 2) if reps > 0 else weight
