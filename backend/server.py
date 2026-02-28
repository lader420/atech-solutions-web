from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
import asyncio
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
import uuid
from datetime import datetime, timezone
import bcrypt
import jwt
import resend

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# JWT Configuration
JWT_SECRET = os.environ.get('JWT_SECRET', 'techfix-secret-key-2024')
JWT_ALGORITHM = "HS256"

# Resend Configuration
resend.api_key = os.environ.get('RESEND_API_KEY', '')
SENDER_EMAIL = os.environ.get('SENDER_EMAIL', 'onboarding@resend.dev')

# Security
security = HTTPBearer()

app = FastAPI(title="TechFix Pro API")
api_router = APIRouter(prefix="/api")

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ==================== MODELS ====================

class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class User(BaseModel):
    user_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    email: EmailStr
    name: str
    role: str = "admin"
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class ServiceCreate(BaseModel):
    name: str
    category: str  # preventive, software, hardware
    description: str
    pathologies: List[str] = []
    supplies: List[str] = []
    base_price: float
    warranty_days: int = 30

class Service(ServiceCreate):
    service_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    is_active: bool = True

class ClientInfo(BaseModel):
    name: str
    phone: str
    email: EmailStr

class EquipmentInfo(BaseModel):
    type: str  # Laptop, PC, Macbook, etc.
    brand: str
    model: str
    serial: str
    aesthetic_condition: str

class OrderCreate(BaseModel):
    client: ClientInfo
    equipment: EquipmentInfo
    accessories: List[str] = []
    services: List[str] = []  # service_ids
    reported_issue: str
    estimated_cost: float
    advance_payment: float = 0

class OrderLog(BaseModel):
    log_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    status: str
    notes: str
    technician: str

class OrderUpdate(BaseModel):
    status: Optional[str] = None
    location: Optional[str] = None
    technical_notes: Optional[str] = None
    final_cost: Optional[float] = None
    components_replaced: Optional[List[str]] = None

class Order(BaseModel):
    order_id: str
    client: ClientInfo
    equipment: EquipmentInfo
    accessories: List[str] = []
    services: List[str] = []
    reported_issue: str
    estimated_cost: float
    advance_payment: float = 0
    final_cost: Optional[float] = None
    remaining_payment: float = 0
    status: str = "received"
    location: str = "Reception"
    technical_notes: str = ""
    components_replaced: List[str] = []
    logs: List[OrderLog] = []
    created_at: str
    updated_at: str

# Order statuses
ORDER_STATUSES = [
    "received",       # Recibido
    "diagnosis",      # En Diagnóstico
    "waiting_parts",  # Esperando Refacción
    "maintenance",    # En Mantenimiento
    "software_test",  # Pruebas de Software
    "ready",          # Listo para Entrega
    "delivered",      # Entregado
    "warranty"        # Garantía
]

STATUS_LABELS = {
    "received": "Recibido",
    "diagnosis": "En Diagnóstico",
    "waiting_parts": "Esperando Refacción",
    "maintenance": "En Mantenimiento",
    "software_test": "Pruebas de Software",
    "ready": "Listo para Entrega",
    "delivered": "Entregado",
    "warranty": "En Garantía"
}

# ==================== HELPERS ====================

def generate_order_id():
    year = datetime.now().year
    return f"TC-{year}-{str(uuid.uuid4())[:8].upper()}"

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())

def create_token(user_id: str, email: str) -> str:
    payload = {
        "user_id": user_id,
        "email": email,
        "exp": datetime.now(timezone.utc).timestamp() + 86400 * 7  # 7 days
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user = await db.users.find_one({"user_id": payload["user_id"]}, {"_id": 0})
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

async def send_status_email(order: dict, new_status: str):
    if not resend.api_key:
        logger.warning("Resend API key not configured, skipping email")
        return
    
    status_label = STATUS_LABELS.get(new_status, new_status)
    try:
        params = {
            "from": SENDER_EMAIL,
            "to": [order["client"]["email"]],
            "subject": f"TechFix Pro - Actualización de tu orden {order['order_id']}",
            "html": f"""
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
                <h2 style="color: #3B82F6;">TechFix Pro</h2>
                <p>Hola <strong>{order['client']['name']}</strong>,</p>
                <p>Tu orden <strong>{order['order_id']}</strong> ha sido actualizada.</p>
                <div style="background: #f3f4f6; padding: 20px; border-radius: 8px; margin: 20px 0;">
                    <p style="margin: 0; font-size: 18px;">Nuevo estado: <strong style="color: #3B82F6;">{status_label}</strong></p>
                </div>
                <p><strong>Equipo:</strong> {order['equipment']['brand']} {order['equipment']['model']}</p>
                <p>Puedes rastrear tu orden en cualquier momento con tu código: <strong>{order['order_id']}</strong></p>
                <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;">
                <p style="color: #6b7280; font-size: 12px;">TechFix Pro - Centro de Soporte Técnico</p>
            </div>
            """
        }
        await asyncio.to_thread(resend.Emails.send, params)
        logger.info(f"Email sent to {order['client']['email']}")
    except Exception as e:
        logger.error(f"Failed to send email: {str(e)}")

# ==================== AUTH ROUTES ====================

@api_router.post("/auth/register")
async def register(data: UserCreate):
    existing = await db.users.find_one({"email": data.email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    user = User(email=data.email, name=data.name)
    user_dict = user.model_dump()
    user_dict["password_hash"] = hash_password(data.password)
    
    await db.users.insert_one(user_dict)
    token = create_token(user.user_id, user.email)
    
    return {"token": token, "user": {"user_id": user.user_id, "email": user.email, "name": user.name}}

@api_router.post("/auth/login")
async def login(data: UserLogin):
    user = await db.users.find_one({"email": data.email}, {"_id": 0})
    if not user or not verify_password(data.password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    token = create_token(user["user_id"], user["email"])
    return {"token": token, "user": {"user_id": user["user_id"], "email": user["email"], "name": user["name"]}}

@api_router.get("/auth/me")
async def get_me(user: dict = Depends(get_current_user)):
    return {"user_id": user["user_id"], "email": user["email"], "name": user["name"]}

# ==================== SERVICE ROUTES ====================

@api_router.get("/services", response_model=List[Service])
async def get_services():
    services = await db.services.find({"is_active": True}, {"_id": 0}).to_list(100)
    return services

@api_router.get("/services/{service_id}")
async def get_service(service_id: str):
    service = await db.services.find_one({"service_id": service_id}, {"_id": 0})
    if not service:
        raise HTTPException(status_code=404, detail="Service not found")
    return service

@api_router.post("/services", response_model=Service)
async def create_service(data: ServiceCreate, user: dict = Depends(get_current_user)):
    service = Service(**data.model_dump())
    await db.services.insert_one(service.model_dump())
    return service

@api_router.put("/services/{service_id}")
async def update_service(service_id: str, data: ServiceCreate, user: dict = Depends(get_current_user)):
    result = await db.services.update_one(
        {"service_id": service_id},
        {"$set": data.model_dump()}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Service not found")
    return await db.services.find_one({"service_id": service_id}, {"_id": 0})

@api_router.delete("/services/{service_id}")
async def delete_service(service_id: str, user: dict = Depends(get_current_user)):
    result = await db.services.update_one(
        {"service_id": service_id},
        {"$set": {"is_active": False}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Service not found")
    return {"message": "Service deleted"}

# ==================== ORDER ROUTES ====================

@api_router.post("/orders")
async def create_order(data: OrderCreate, user: dict = Depends(get_current_user)):
    now = datetime.now(timezone.utc).isoformat()
    order_id = generate_order_id()
    
    order = {
        "order_id": order_id,
        "client": data.client.model_dump(),
        "equipment": data.equipment.model_dump(),
        "accessories": data.accessories,
        "services": data.services,
        "reported_issue": data.reported_issue,
        "estimated_cost": data.estimated_cost,
        "advance_payment": data.advance_payment,
        "final_cost": None,
        "remaining_payment": data.estimated_cost - data.advance_payment,
        "status": "received",
        "location": "Recepción",
        "technical_notes": "",
        "components_replaced": [],
        "logs": [{
            "log_id": str(uuid.uuid4()),
            "timestamp": now,
            "status": "received",
            "notes": "Equipo recibido en el centro de servicio",
            "technician": user["name"]
        }],
        "created_at": now,
        "updated_at": now
    }
    
    await db.orders.insert_one(order)
    
    # Send email notification
    await send_status_email(order, "received")
    
    # Remove _id before returning
    order.pop("_id", None)
    return order

@api_router.get("/orders")
async def get_orders(status: Optional[str] = None, user: dict = Depends(get_current_user)):
    query = {}
    if status:
        query["status"] = status
    orders = await db.orders.find(query, {"_id": 0}).sort("created_at", -1).to_list(1000)
    return orders

@api_router.get("/orders/{order_id}")
async def get_order(order_id: str, user: dict = Depends(get_current_user)):
    order = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@api_router.put("/orders/{order_id}")
async def update_order(order_id: str, data: OrderUpdate, user: dict = Depends(get_current_user)):
    order = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    
    update_data = {"updated_at": datetime.now(timezone.utc).isoformat()}
    old_status = order["status"]
    
    if data.status and data.status != old_status:
        update_data["status"] = data.status
        # Add log entry
        log_entry = {
            "log_id": str(uuid.uuid4()),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": data.status,
            "notes": data.technical_notes or f"Estado actualizado a {STATUS_LABELS.get(data.status, data.status)}",
            "technician": user["name"]
        }
        await db.orders.update_one(
            {"order_id": order_id},
            {"$push": {"logs": log_entry}}
        )
    
    if data.location:
        update_data["location"] = data.location
    if data.technical_notes:
        update_data["technical_notes"] = data.technical_notes
    if data.final_cost is not None:
        update_data["final_cost"] = data.final_cost
        update_data["remaining_payment"] = data.final_cost - order["advance_payment"]
    if data.components_replaced:
        update_data["components_replaced"] = data.components_replaced
    
    await db.orders.update_one({"order_id": order_id}, {"$set": update_data})
    
    # Send email if status changed
    if data.status and data.status != old_status:
        updated_order = await db.orders.find_one({"order_id": order_id}, {"_id": 0})
        await send_status_email(updated_order, data.status)
    
    return await db.orders.find_one({"order_id": order_id}, {"_id": 0})

@api_router.post("/orders/{order_id}/log")
async def add_order_log(order_id: str, notes: str, user: dict = Depends(get_current_user)):
    order = await db.orders.find_one({"order_id": order_id})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    
    log_entry = {
        "log_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": order["status"],
        "notes": notes,
        "technician": user["name"]
    }
    
    await db.orders.update_one(
        {"order_id": order_id},
        {
            "$push": {"logs": log_entry},
            "$set": {"updated_at": datetime.now(timezone.utc).isoformat()}
        }
    )
    
    return log_entry

# ==================== PUBLIC TRACKING ====================

@api_router.get("/track/{order_id}")
async def track_order(order_id: str):
    order = await db.orders.find_one({"order_id": order_id.upper()}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    
    # Return limited info for public tracking
    return {
        "order_id": order["order_id"],
        "status": order["status"],
        "status_label": STATUS_LABELS.get(order["status"], order["status"]),
        "equipment": {
            "type": order["equipment"]["type"],
            "brand": order["equipment"]["brand"],
            "model": order["equipment"]["model"]
        },
        "created_at": order["created_at"],
        "updated_at": order["updated_at"],
        "logs": [{"timestamp": log["timestamp"], "status": log["status"], "notes": log["notes"]} for log in order["logs"]]
    }

@api_router.get("/statuses")
async def get_statuses():
    return {"statuses": ORDER_STATUSES, "labels": STATUS_LABELS}

# ==================== DASHBOARD STATS ====================

@api_router.get("/stats")
async def get_stats(user: dict = Depends(get_current_user)):
    total = await db.orders.count_documents({})
    by_status = {}
    for status in ORDER_STATUSES:
        by_status[status] = await db.orders.count_documents({"status": status})
    
    # Today's orders
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    today_count = await db.orders.count_documents({"created_at": {"$gte": today}})
    
    return {
        "total": total,
        "by_status": by_status,
        "today": today_count
    }

# Include router
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
