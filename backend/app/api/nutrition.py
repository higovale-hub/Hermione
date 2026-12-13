"""Nutrition API - TACO & TBCA food composition lookup, substitutions & meal evaluation."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.auth import get_current_user
from app.core.food_tables import (
    evaluate_meal,
    find_equivalent_substitutions,
    load_food_db,
    scale_nutrients,
    search_foods,
)
from app.models.user import User

router = APIRouter()


class MealItemRequest(BaseModel):
    """Single food item + gram weight for meal energetic evaluation."""

    food: str = Field(..., min_length=2, max_length=150)
    grams: float = Field(default=100.0, gt=0, le=5000)


class MealEvaluationRequest(BaseModel):
    """List of foods composing a meal or daily plan."""

    items: list[MealItemRequest] = Field(..., min_length=1, max_length=50)


@router.get("/foods")
async def query_foods(
    q: str = Query(..., min_length=2, max_length=150),
    grams: float = Query(default=100.0, gt=0, le=5000),
    source: str | None = Query(default=None, description="Optional filter: taco, tbca, biodiversidade"),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
):
    """Search official TACO 4th ed. and TBCA/USP food composition tables."""
    results = search_foods(query=q, source=source, limit=limit)
    if grams != 100.0:
        for item in results:
            if item.get("per_100g"):
                item["scaled_for_grams"] = {
                    "grams": grams,
                    "nutrients": scale_nutrients(item["per_100g"], grams),
                }
    return {
        "query": q,
        "grams": grams,
        "total_database_foods": len(load_food_db()),
        "count": len(results),
        "results": results,
    }


@router.get("/substitutions")
async def get_food_substitutions(
    food: str = Query(..., min_length=2, max_length=150),
    grams: float = Query(default=100.0, gt=0, le=5000),
    by: str = Query(default="carbs", pattern="^(carbs|protein|kcal|lipids)$"),
    limit: int = Query(default=5, ge=1, le=20),
    current_user: User = Depends(get_current_user),
):
    """Calculate exact gram equivalents for a food based on carbs, protein, kcal, or lipids."""
    result = find_equivalent_substitutions(food_query=food, grams=grams, by=by, limit=limit)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Food '{food}' not found with numeric value for '{by}'",
        )
    return result


@router.post("/evaluate-meal")
async def evaluate_meal_endpoint(
    request: MealEvaluationRequest,
    current_user: User = Depends(get_current_user),
):
    """Calculate total energy, macros (%VCT) and micronutrients of a meal using TACO/TBCA."""
    return evaluate_meal([item.model_dump() for item in request.items])
