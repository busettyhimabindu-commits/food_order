from typing import Optional
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.restaurant import Restaurant
from app.models.user import User
from app.utils.auth_utils import get_current_user_optional
from app.schemas.schemas import ChatbotRequest, ChatbotResponse, FoodItemOut
from app.services.chatbot_engine import process_chatbot_query

router = APIRouter(prefix="/api/chat", tags=["AI Chatbot"])

@router.post("", response_model=ChatbotResponse)
def chatbot_interaction(
    req: ChatbotRequest, 
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_current_user_optional)
):
    user_id = current_user.id if current_user else None
    result = process_chatbot_query(req.message, db, req.order_id, user_id)
    
    formatted_foods = []
    for food in result.get("recommended_foods", []):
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
            "free_delivery_threshold": getattr(restaurant, "free_delivery_threshold", 299.0) if restaurant else 299.0
        }
        formatted_foods.append(FoodItemOut(**f_dict))

    return ChatbotResponse(
        reply=result["reply"],
        recommended_foods=formatted_foods
    )


