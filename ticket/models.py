from django.db import models
from core.models import BaseModel
from passage.models import Passage
from account.models import Account
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
import string
import secrets



class StatusTicket(models.TextChoices):
    RESERVED = "reserved", "Reservado"
    EMITTED = "emitted", "Emitido"
    CANCELED = "canceled", "Cancelado"
    REIMBURSED = "reimbursed", "Reembolsado"


# Status que ocupam uma vaga na passagem
SEAT_STATUSES = (StatusTicket.RESERVED, StatusTicket.EMITTED)


class TicketQuerySet(models.QuerySet):
    def occupying_seat(self):
        return self.filter(status__in=SEAT_STATUSES)


def generate_ticket_code():
    """Generate a unique 8-character alphanumeric ticket code (market standard)"""
    characters = string.ascii_uppercase + string.digits
    return ''.join(secrets.choice(characters) for _ in range(8))


class Ticket(BaseModel):
    PAYMENT_METHOD = [
        ("pix", "Pix"),
        ("dinheiro", "Dinheiro"),
        ("cartao", "Cartão"),
    ]

    FORM_OF_PAYMENT_CARD = [
        ("credito", "Crédito"),
        ("debito", "Débito"),
    ]

    account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        null=True,
        related_name="tickets",
    )

    passage = models.ForeignKey(
        Passage,
        on_delete=models.PROTECT,
        null=True,
        related_name="tickets",
    )

    ticket_code = models.CharField(
        max_length=8,
        unique=True,
        editable=False,
        default=generate_ticket_code,
        help_text="Código único de 8 caracteres para consulta da passagem"
    )

    purchase_datetime = models.DateTimeField(
        auto_now_add=True
    )

    payment_method = models.CharField(
        max_length=10,
        choices=PAYMENT_METHOD,
    )

    subtype_card = models.CharField(
        max_length=10,
        choices=FORM_OF_PAYMENT_CARD,
        blank=True,
    )
    
    price_paid = models.DecimalField(
    max_digits=10,
    decimal_places=2,
    null=True,
    default=0.0,
    validators=[MinValueValidator(0.01)]
    )
    
    status = models.CharField(
    max_length=20,
    choices=StatusTicket.choices,
    default=StatusTicket.RESERVED,
)

    objects = TicketQuerySet.as_manager()

    def save(self, *args, **kwargs):
        """Ensure ticket_code is generated on creation"""
        if not self.ticket_code:
            self.ticket_code = generate_ticket_code()

        # Ensure uniqueness - regenerate if collision occurs
        attempts = 0
        while Ticket.objects.filter(ticket_code=self.ticket_code).exclude(pk=self.pk).exists():
            self.ticket_code = generate_ticket_code()
            attempts += 1
            if attempts > 10:
                raise Exception("Unable to generate unique ticket code")

        super().save(*args, **kwargs)

    def clean(self):
        super().clean()

        if self.payment_method == "cartao" and not self.subtype_card:
            raise ValidationError({
                "subtype_card": "Informe crédito ou débito para pagamentos com cartão."
            })

        if self.payment_method != "cartao" and self.subtype_card:
            raise ValidationError({
                "subtype_card": "O subtipo só deve ser informado para pagamentos com cartão."
            })


    def __str__(self):
        return f"Ticket {self.ticket_code} - {self.account} - {self.passage}"

