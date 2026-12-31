"""Billets PDF envoyés aux participants : une page A4 par billet, à imprimer ou à montrer sur téléphone."""

import io

from fastapi import BackgroundTasks
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from app.core.config import get_settings
from app.models.order import Order
from app.models.ticket import Ticket
from app.tasks.email_tasks import send_notification_email

# Charte PyCon CI 2027, la même que l'interface d'administration.
BRAND_GREEN = HexColor("#11312c")
BRAND_AMBER = HexColor("#ffbc55")
INK = HexColor("#1f1f1f")
MUTED = HexColor("#6b6b6b")
BORDER = HexColor("#d9d9d9")

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 40
CARD_WIDTH = PAGE_WIDTH - 2 * MARGIN
HEADER_HEIGHT = 90
QR_SIZE = 200


def build_tickets_pdf(order: Order, tickets: list[Ticket]) -> bytes:
    """Un PDF pour toute la commande, une page par billet. order.ticket_category doit être chargé."""
    settings = get_settings()
    buffer = io.BytesIO()
    pdf = Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"Billets {settings.event_name} - commande {order.id}")
    pdf.setAuthor(settings.event_name)

    for index, ticket in enumerate(tickets, start=1):
        _draw_ticket(pdf, order, ticket, index, len(tickets), settings)
        pdf.showPage()

    pdf.save()
    return buffer.getvalue()


def tickets_pdf_filename(order: Order) -> str:
    return f"billets_pycon_ci_commande_{order.id}.pdf"


def send_tickets_email(background_tasks: BackgroundTasks, order: Order, tickets: list[Ticket], resent: bool = False) -> None:
    """Envoie les billets au client, en PDF joint. order.ticket_category doit être chargé."""
    settings = get_settings()
    count = len(tickets)
    plural = "s" if count > 1 else ""
    invited = order.promo_code_id is not None
    intro = (
        f"Comme demandé, voici à nouveau vos billet{plural} pour {settings.event_name}."
        if resent
        else f"Votre invitation est confirmée. Voici votre billet gratuit pour {settings.event_name}."
        if invited
        else f"Merci pour votre achat : votre paiement est confirmé. Voici vos billet{plural} pour {settings.event_name}."
    )
    message = (
        f"Bonjour {order.customer_name},\n\n"
        f"{intro}\n\n"
        f"Commande n° {order.id} : {count} billet{plural} « {order.ticket_category.name} »\n"
        f"Dates : {settings.event_dates}\n"
        f"Lieu : {settings.event_venue}\n\n"
        f"Vos billets sont dans le PDF joint, un billet par page. Le jour J, présentez-les à l'entrée, "
        f"imprimés ou sur votre téléphone. Chaque billet n'est valable qu'une seule fois : ne les partagez pas.\n\n"
        f"À bientôt,\nL'équipe {settings.event_name}"
    )
    send_notification_email(
        background_tasks,
        recipient=order.customer_email,
        subject=f"Vos billets - {settings.event_name}",
        message=message,
        attachments=[{"filename": tickets_pdf_filename(order), "content": build_tickets_pdf(order, tickets)}],
    )


def _draw_ticket(pdf: Canvas, order: Order, ticket: Ticket, index: int, total: int, settings) -> None:
    card_top = PAGE_HEIGHT - MARGIN
    card_bottom = card_top - 540

    # Cadre du billet et bandeau de l'événement.
    pdf.setStrokeColor(BORDER)
    pdf.setLineWidth(1)
    pdf.roundRect(MARGIN, card_bottom, CARD_WIDTH, card_top - card_bottom, 12, stroke=1, fill=0)
    pdf.setFillColor(BRAND_GREEN)
    pdf.roundRect(MARGIN, card_top - HEADER_HEIGHT, CARD_WIDTH, HEADER_HEIGHT, 12, stroke=0, fill=1)
    # Coins inférieurs du bandeau à angle droit.
    pdf.rect(MARGIN, card_top - HEADER_HEIGHT, CARD_WIDTH, 12, stroke=0, fill=1)

    pdf.setFillColor(white)
    pdf.setFont("Helvetica-Bold", 24)
    pdf.drawString(MARGIN + 24, card_top - 44, settings.event_name)
    pdf.setFillColor(BRAND_AMBER)
    pdf.setFont("Helvetica", 12)
    label = "Billet d'entrée" if total == 1 else f"Billet d'entrée {index} / {total}"
    pdf.drawString(MARGIN + 24, card_top - 66, label)

    # Colonne de gauche : informations ; colonne de droite : QR code.
    qr_x = MARGIN + CARD_WIDTH - 24 - QR_SIZE
    text_x = MARGIN + 24
    text_width = qr_x - text_x - 24
    y = card_top - HEADER_HEIGHT - 40

    fields = [
        ("Titulaire", order.customer_name),
        ("Catégorie", order.ticket_category.name),
        ("Dates", settings.event_dates),
        ("Lieu", settings.event_venue),
        ("Commande", f"n° {order.id}"),
    ]
    for name, value in fields:
        pdf.setFillColor(MUTED)
        pdf.setFont("Helvetica", 9)
        pdf.drawString(text_x, y, name.upper())
        y -= 18
        pdf.setFillColor(INK)
        pdf.setFont("Helvetica-Bold", 14)
        for line in simpleSplit(value, "Helvetica-Bold", 14, text_width):
            pdf.drawString(text_x, y, line)
            y -= 18
        y -= 12

    qr_top = card_top - HEADER_HEIGHT - 28
    _draw_qr(pdf, ticket.qr_code, qr_x, qr_top - QR_SIZE)
    # Le code en clair, à saisir à la main si le QR code ne se lit pas.
    pdf.setFillColor(MUTED)
    pdf.setFont("Courier", 8.5)
    pdf.drawCentredString(qr_x + QR_SIZE / 2, qr_top - QR_SIZE - 14, ticket.qr_code)

    # Ligne de séparation et consignes.
    separator_y = card_bottom + 100
    pdf.setStrokeColor(BORDER)
    pdf.setDash(4, 4)
    pdf.line(MARGIN + 24, separator_y, MARGIN + CARD_WIDTH - 24, separator_y)
    pdf.setDash()

    pdf.setFillColor(INK)
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(text_x, separator_y - 26, "À l'entrée")
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica", 10)
    instructions = (
        "Présentez ce billet, imprimé ou sur votre téléphone. Chaque billet n'est valable qu'une seule fois : "
        "ne le partagez pas, la première personne qui le présente est celle qui entre."
    )
    y = separator_y - 44
    for line in simpleSplit(instructions, "Helvetica", 10, CARD_WIDTH - 48):
        pdf.drawString(text_x, y, line)
        y -= 14


def _draw_qr(pdf: Canvas, data: str, x: float, y: float) -> None:
    widget = QrCodeWidget(data, barLevel="M")
    left, bottom, right, top = widget.getBounds()
    width, height = right - left, top - bottom
    drawing = Drawing(QR_SIZE, QR_SIZE, transform=[QR_SIZE / width, 0, 0, QR_SIZE / height, 0, 0])
    drawing.add(widget)
    renderPDF.draw(drawing, pdf, x, y)
