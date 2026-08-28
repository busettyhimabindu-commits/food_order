from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app.models.user import User
from app.models.restaurant import Restaurant
from app.schemas.schemas import RecommendedFoodItemOut
from app.services.recommendation_engine import get_recommendations_for_user
from app.utils.auth_utils import get_current_user_optional

router = APIRouter(prefix="/api/recommendations", tags=["AI Recommendations"])

@router.get("", response_model=List[RecommendedFoodItemOut])
def get_user_recommendations(limit: int = 8, current_user: User = Depends(get_current_user_optional), db: Session = Depends(get_db)):
    user_id = current_user.id if current_user else 1 # Default demo customer if unauthenticated
    recs = get_recommendations_for_user(user_id=user_id, db=db, limit=limit)

    output = []
    for food, score, reason in recs:
        restaurant = db.query(Restaurant).filter(Restaurant.id == food.restaurant_id).first()
        f_dict = {
            "id": food.id,
            "restaurant_id": food.restaurant_id,
            "name": food.name,
            "description": food.description,
            "category": food.category,
            "cuisine": food.cuisine,
            "price": food.price,
            "is_veg": food.is_veg,
            "is_vegan": food.is_vegan,
            "spice_level": food.spice_level,
            "calories": food.calories,
            "image_url": food.image_url,
            "is_available": food.is_available,
            "rating": food.rating,
            "total_ratings": food.total_ratings,
            "created_at": food.created_at,
            "restaurant_name": restaurant.name if restaurant else "Restaurant",
            "free_delivery_threshold": getattr(restaurant, "free_delivery_threshold", 299.0) if restaurant else 299.0,
            "recommendation_score": score,
            "recommendation_reason": reason
        }
        output.append(RecommendedFoodItemOut(**f_dict))

    return output
