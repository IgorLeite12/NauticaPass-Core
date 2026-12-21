from django.db import models
from django.core.validators import MinValueValidator
from django.core.exceptions import ValidationError
from django.utils import timezone
from core.models import BaseModel
from vessel.models import Vessel


class City(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name

class PassageQuerySet(models.QuerySet):
    def with_occupied_seats(self):
        from ticket.models import SEAT_STATUSES  # evita import circular
        return self.annotate(occupied_seats=models.Count(
            'tickets', filter=models.Q(tickets__status__in=SEAT_STATUSES)
        ))


class Passage(BaseModel):
    vessel = models.ForeignKey(
        Vessel,
        on_delete=models.PROTECT,
        related_name="passages"
    )
    
    origin = models.ForeignKey(
        City,
        on_delete=models.PROTECT,
        related_name="origin_passage"
    )
    
    destination = models.ForeignKey(
        City,
        on_delete=models.PROTECT,
        related_name="destination_passage"
    )
    
    departure_time = models.DateTimeField(
        blank=True,
        null=True,
        default=timezone.now
    )
    
    arrival_time = models.DateTimeField(
        blank=True,
        null=True,
        default=timezone.now
    )
    
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        default=0.0,
        validators=[MinValueValidator(0.01)]
    )
    
    objects = PassageQuerySet.as_manager()

    @property
    def available_seats(self):
        """Capacidade da embarcação menos os tickets que ocupam vaga."""
        occupied = getattr(self, 'occupied_seats', None)
        if occupied is None:
            occupied = self.tickets.occupying_seat().count()
        return max(self.vessel.capacity - occupied, 0)

    def clean(self):
        super().clean()

        if (
            self.departure_time
            and self.arrival_time
            and self.arrival_time <= self.departure_time
        ):
            raise ValidationError({
                "arrival_time": "A chegada deve ocorrer após a partida."
            })

        if self.origin_id and self.destination_id:
            if self.origin_id == self.destination_id:
                raise ValidationError({
                    "destination": "A origem e o destino devem ser diferentes."
                })
    

    def __str__(self):
        return (
            f"{self.origin} → {self.destination} "
            f"- Vessel: {self.vessel} "
            f"- Price: R$ {self.price:.2f}"
        )