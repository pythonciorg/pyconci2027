from datetime import date

from pydantic import BaseModel


class CategoryStat(BaseModel):
    category_id: int
    name: str
    quota: int
    sold: int
    fill_rate: float  # pourcentage, ex: 42.5


class DailySales(BaseModel):
    day: date
    tickets: int
    revenue: float


class DashboardStats(BaseModel):
    total_users: int
    total_tickets_valid: int
    total_tickets_cancelled: int
    total_rooms_capacity: int
    categories: list[CategoryStat]
    # Ventes : uniquement les commandes payées.
    revenue_total: float = 0.0
    orders_paid: int = 0
    orders_pending: int = 0
    sales_by_day: list[DailySales] = []