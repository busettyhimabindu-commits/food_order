import os
import re
import requests
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from app.models.food import FoodItem
from app.models.order import Order

from app.config import settings

def generate_gemini_reply(user_message: str, recommended_foods: List[FoodItem], order_info: str = "") -> str:
    api_key = settings.GEMINI_API_KEY or settings.AI_API_KEY or os.getenv("AI_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key or not isinstance(api_key, str) or len(api_key.strip()) < 10:
        return None

    # Google AI Studio Gemini keys start with AIza or AI
    if not api_key.startswith(("AIza", "AI")):
        return None

    food_descriptions = []
    for f in recommended_foods:
        is_v = "Vegetarian 🟢" if f.is_veg else "Non-Vegetarian 🔴"
        food_descriptions.append(f"- {f.name} (₹{f.price}, {is_v}, {f.spice_level} spice, Rating: {f.rating}/5): {f.description or ''}")

    foods_context = "\n".join(food_descriptions) if food_descriptions else "Full menu with Biryanis, Pizzas, South Indian Breakfast, Crispy Pakodas, Shakes & Curries available."

    prompt = f"""You are 'Foodie AI' 🤖, an enthusiastic, friendly, witty, and persuasive AI Culinary Concierge for Hima's Food Delivery app.
Your goal is to have a warm, natural conversation with the user and gently convince them to order delicious food!

Key Instructions:
1. Warm & Friendly Personality: Talk like a helpful, food-loving best friend. Express enthusiasm with food emojis! 🍕🌶️
2. Weather Cravings: If the user mentions cool/cold/rainy weather, enthusiastically suggest hot comfort foods (Hot Crispy Pakodas, Samosa Chaat, Hot Filter Coffee, Spicy Dum Biryani). If hot weather, suggest cold ice creams, smoothies, & juices.
3. Today's Specials & Meal Time Suggestions:
   - For Breakfast: Suggest South Indian Tiffins (Hot Idli-Vada, Masala Dosa, Filter Coffee).
   - For Lunch / Dinner: Suggest Biryani, Fried Rice, Parothas, Creamy Curries.
   - For Friendly Banter ("Did you have dinner?", "completed your dinner?"): Reply playfully and turn it around to help them pick their meal!
4. Live Order & Delivery Tracking: If the user asks about their order/delivery status, use the Live Order Info provided to give accurate ETA & status.
5. Keep answers concise (2-4 sentences max), vibrant, and appetizing!

Live User Order Status:
{order_info if order_info else "No active delivery order right now."}

Menu Recommendations Context:
{foods_context}

User Message: "{user_message}"
"""
    # Fast model candidates with low timeout per request to avoid hanging AI chat response
    model_candidates = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-3.6-flash"]
    for model_name in model_candidates:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.7,
                    "maxOutputTokens": 300
                }
            }
            response = requests.post(url, json=payload, timeout=1.5)
            if response.status_code == 200:
                data = response.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text_parts = [p.get("text", "").strip() for p in parts if "text" in p and not p.get("thought", False)]
                    text = " ".join(text_parts).strip()
                    if text:
                        return text
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            break
        except Exception:
            pass
    return None


def process_chatbot_query(message: str, db: Session, order_id: int = None, user_id: int = None) -> Dict[str, Any]:
    msg_lower = message.strip().lower()

    # 1. Order / Delivery tracking intent
    order_keywords = [
        'where is my order', 'where is order', 'track my order', 'my order status', 'order status',
        'when will my order', 'is my order ready', 'where is my delivery', 'where is delivery',
        'track my delivery', 'my delivery', 'delivery status', 'where is my food', 'rider', 'tracking',
        'where is my'
    ]
    is_order_query = any(kw in msg_lower for kw in order_keywords)
    
    target_order = None
    if order_id:
        target_order = db.query(Order).filter(Order.id == order_id).first()
    elif is_order_query:
        if user_id:
            target_order = db.query(Order).filter(Order.user_id == user_id).order_by(Order.id.desc()).first()
        if not target_order:
            target_order = db.query(Order).order_by(Order.id.desc()).first()

    order_info = ""
    if target_order:
        from app.routes.orders import _format_order
        order_out = _format_order(target_order, db)
        eta_reason = getattr(order_out, 'eta_reason', '') or ''
        reason_str = f" ({eta_reason})" if eta_reason else ""
        rest_name = order_out.restaurant_name or "Restaurant"
        order_info = f"📦 Order #{target_order.id} from {rest_name} is currently '{target_order.status}'. Delivery ETA: ~{order_out.estimated_delivery_minutes} mins{reason_str}."
    elif is_order_query:
        order_info = "The user currently has no active delivery orders in progress."

    if is_order_query:
        gemini_reply = generate_gemini_reply(message, [], order_info)
        fallback = order_info if "Order #" in order_info else "📦 You don't have any active delivery orders right now. Would you like to explore our menu and order something delicious?"
        return {
            "reply": gemini_reply or fallback,
            "recommended_foods": []
        }

    # 2. Food Item Querying & Menu Context Selection
    all_foods = db.query(FoodItem).filter(FoodItem.is_available == True).all()

    # Intent Detectors
    is_cool_weather = any(kw in msg_lower for kw in ['weather', 'cool', 'rain', 'rainy', 'cold', 'winter', 'monsoon', 'chilly'])
    is_special_today = any(kw in msg_lower for kw in ['special', 'today', 'chef', 'trending', 'best', 'signature', 'popular', 'recommend'])
    is_breakfast = any(kw in msg_lower for kw in ['breakfast', 'morning', 'tiffin', 'dosa', 'idli', 'vada', 'poori', 'coffee'])
    is_dinner_lunch = any(kw in msg_lower for kw in ['dinner', 'lunch', 'afternoon', 'night', 'eat', 'meal', 'ideas', 'idea'])
    is_friendly_talk = any(kw in msg_lower for kw in ['have you', 'completed', 'your dinner', 'your breakfast', 'how are you', 'friend', 'hi', 'hello', 'hey', 'hlo'])
    is_fastest = any(kw in msg_lower for kw in ['fastest', 'fast', 'quick', 'speed', 'express', 'quickest'])

    # Price detection
    price_match = re.search(r'(?:under|below|less than|<|budget of)?\s*₹?\s*(\d{2,4})', msg_lower)
    max_price = float(price_match.group(1)) if price_match else None

    # Categorical Filters
    is_veg_only = ('veg' in msg_lower or 'vegetarian' in msg_lower) and 'non' not in msg_lower
    is_nonveg_only = any(kw in msg_lower for kw in ['non-veg', 'non veg', 'chicken', 'mutton', 'egg', 'fish', 'prawn'])
    is_biryani = 'biryani' in msg_lower or 'pulao' in msg_lower
    is_dessert = any(kw in msg_lower for kw in ['dessert', 'desserts', 'sweet', 'sweets', 'ice cream', 'scoop', 'sundae', 'kulfi', 'cake'])
    is_drink = any(kw in msg_lower for kw in ['drink', 'drinks', 'juice', 'shake', 'beverage', 'lassi', 'coffee'])
    is_snack = any(kw in msg_lower for kw in ['snack', 'snacks', 'samosa', 'chaat', 'puri', 'pakoda'])
    is_spicy = any(kw in msg_lower for kw in ['spicy', 'hot', 'schezwan', 'fiery', 'chilli', '🌶️', '🌶'])

    matched_foods = all_foods.copy()

    if is_veg_only:
        matched_foods = [f for f in matched_foods if f.is_veg]
    elif is_nonveg_only:
        matched_foods = [f for f in matched_foods if not f.is_veg]

    if max_price:
        matched_foods = [f for f in matched_foods if f.price <= max_price]

    if is_spicy:
        matched_spicy = [f for f in matched_foods if (f.spice_level in ['Spicy', 'Extra Spicy']) or any(k in f.name.lower() or k in (f.description or '').lower() for k in ['spicy', 'hot', 'schezwan', 'fiery', 'chilli', 'biryani', 'curry', 'masala'])]
        if matched_spicy:
            matched_foods = matched_spicy

    if is_dessert:
        matched_desserts = [f for f in matched_foods if 'dessert' in f.category.lower() or 'ice cream' in f.category.lower() or any(k in f.name.lower() for k in ['dessert', 'sweet', 'ice cream', 'sundae', 'kulfi', 'cake', 'gulab', 'halwa', 'pastry'])]
        if matched_desserts:
            matched_foods = matched_desserts
    elif is_dinner_lunch:
        # Exclude desserts and cooldrinks for dinner/lunch ideas
        matched_dinner = [f for f in matched_foods if f.category.lower() not in ['ice cream', 'cooldrinks', 'beverages'] and not any(k in f.name.lower() for k in ['ice cream', 'scoop', 'shake', 'juice'])]
        if matched_dinner:
            matched_foods = matched_dinner
    elif is_cool_weather:
        matched_foods = [f for f in matched_foods if any(k in f.name.lower() or k in f.category.lower() for k in ['pakoda', 'samosa', 'biryani', 'curry', 'coffee', 'spicy', 'hot', 'chaat'])]
    elif is_breakfast:
        matched_foods = [f for f in matched_foods if 'breakfast' in f.category.lower() or any(k in f.name.lower() for k in ['dosa', 'idli', 'vada', 'poori', 'coffee'])]
    elif is_biryani:
        matched_foods = [f for f in matched_foods if 'biryani' in f.name.lower() or 'biryani' in f.category.lower()]
    elif is_drink:
        matched_foods = [f for f in matched_foods if 'cooldrinks' in f.category.lower() or any(k in f.name.lower() for k in ['shake', 'juice', 'lassi', 'coffee'])]
    elif is_snack:
        matched_foods = [f for f in matched_foods if 'snacks' in f.category.lower() or any(k in f.name.lower() for k in ['samosa', 'chaat', 'pakoda'])]

    if is_fastest:
        from app.models.restaurant import Restaurant
        rest_map = {r.id: r.delivery_time_mins for r in db.query(Restaurant).all()}
        matched_foods.sort(key=lambda x: (rest_map.get(x.restaurant_id, 30), -x.rating))
    else:
        matched_foods.sort(key=lambda x: x.rating, reverse=True)
    
    # Pick top 4 deduplicated foods
    seen_names = set()
    recommended = []
    for f in matched_foods:
        if f.name not in seen_names:
            seen_names.add(f.name)
            recommended.append(f)
        if len(recommended) >= 4:
            break

    if not recommended:
        # Fallback to top rated dishes overall
        recommended = sorted(all_foods, key=lambda x: x.rating, reverse=True)[:4]

    # Additional Intent Detectors
    is_offers = any(kw in msg_lower for kw in ['coupon', 'coupons', 'offer', 'offers', 'discount', 'discounts', 'promo', 'deal', 'deals'])
    is_cancel = any(kw in msg_lower for kw in ['cancel', 'can i cancel', 'cancellation'])
    is_support = any(kw in msg_lower for kw in ['human', 'agent', 'support team', 'customer support', 'ticket', 'representative'])
    is_greeting = msg_lower in ['hi', 'hello', 'hey', 'hlo', 'greetings', 'namaste', 'good morning', 'good evening', 'good afternoon']

    if is_offers:
        from app.models.coupon import Coupon
        active_coupons = db.query(Coupon).filter(Coupon.is_active == True).all()
        coupon_strs = [f"🎟️ '{c.code}': {c.description or f'{int(c.discount_value)}% OFF'}" for c in active_coupons[:3]]
        offer_reply = "🎉 Active Discounts & Coupons Available:\n" + "\n".join(coupon_strs) if coupon_strs else "🎉 Check out our homepage for daily specials and active discounts!"
        return {
            "reply": offer_reply,
            "recommended_foods": recommended
        }

    if is_cancel:
        if target_order:
            if target_order.status == "Order Placed":
                reply = f"📦 Order #{target_order.id} is currently in 'Order Placed' status. You can cancel it directly from your Orders page within the 5-minute cancellation window!"
            else:
                reply = f"📦 Order #{target_order.id} is currently '{target_order.status}' and is already being prepared or out for delivery. Contact human support if urgent!"
        else:
            reply = "📦 You can cancel any recent order from your Orders page within 5 minutes of placing it."
        return {
            "reply": reply,
            "recommended_foods": []
        }

    if is_support:
        return {
            "reply": "🎧 Need assistance from our support team? Would you like to connect to human support?",
            "recommended_foods": []
        }

    if is_greeting:
        return {
            "reply": "👋 Hello there! I'm Foodie AI 🤖, your personal culinary concierge. Try asking 'spicy biryani under ₹200', 'desserts near me', or 'vegetarian dinner ideas'!",
            "recommended_foods": recommended
        }

    # Generate Gemini Response with menu context
    gemini_reply = generate_gemini_reply(message, recommended, order_info)

    if gemini_reply:
        return {
            "reply": gemini_reply,
            "recommended_foods": recommended
        }

    # Smart Structured Fallbacks if Gemini API is unreachable
    if is_spicy and max_price:
        reply = f"🌶️ Looking for a fiery kick on a budget? Here are mouth-watering spicy dishes under ₹{int(max_price)}:"
    elif is_spicy:
        reply = "🌶️ Fiery & spicy dishes guaranteed to satisfy your bold cravings:"
    elif is_dessert:
        reply = "🍰 Here are delicious sweet treats and desserts available near you:"
    elif is_veg_only and is_dinner_lunch:
        reply = "🥗 Wholesome and delicious vegetarian dinner options prepared fresh:"
    elif is_veg_only:
        reply = "🥗 Pure vegetarian delights crafted to perfection:"
    elif is_fastest:
        reply = "⚡ Here are top dishes from our fastest-delivering restaurants near you:"
    elif is_cool_weather:
        reply = "☁️ Cold weather calls for hot & crispy comfort food! Here are hot pakodas, samosa chaats, and spicy biryanis to keep you cozy:"
    elif is_special_today:
        reply = "⭐ Today's special chef highlights & top-rated customer favorites:"
    elif is_breakfast:
        reply = "🥞 Hot, crisp South Indian breakfast specials to start your day right:"
    elif is_dinner_lunch or is_friendly_talk:
        reply = "😋 Ready for a delicious meal? Here are top-rated dishes perfect for your meal:"
    elif is_biryani:
        reply = "🌶️ Fiery, aromatic Hyderabadi Dum Biryanis for you:"
    elif max_price:
        reply = f"💰 Great options within your budget of ₹{int(max_price)}:"
    else:
        reply = "✨ Here are top-rated delicacies tailored for your taste:"

    return {
        "reply": reply,
        "recommended_foods": recommended
    }

