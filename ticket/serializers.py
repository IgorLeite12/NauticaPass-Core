from rest_framework import serializers
from django.utils import timezone
from django.db import transaction
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from passage.models import Passage, City
from account.models import Account
from .models import Ticket, StatusTicket


class TicketSerializer(serializers.ModelSerializer):
    account = serializers.PrimaryKeyRelatedField(read_only=True)
    passage = serializers.PrimaryKeyRelatedField(
        queryset=Passage.objects.all(),
        help_text="ID da passagem a ser reservada"
    )

    class Meta:
        model = Ticket
        fields = [
            'id', 'ticket_code', 'account', 'passage', 'purchase_datetime',
            'payment_method', 'subtype_card', 'price_paid',
            'status', 'created_at', 'updated_at'
        ]
        # status e price_paid são definidos apenas pelo servidor
        read_only_fields = [
            'id', 'ticket_code', 'account', 'purchase_datetime',
            'price_paid', 'status', 'created_at', 'updated_at'
        ]

    def validate_passage(self, value):
        """Validate passage exists and has available seats"""
        if value is None:
            raise serializers.ValidationError("A passagem é obrigatória.")

        if value.available_seats <= 0:
            raise serializers.ValidationError("Esta passagem não possui assentos disponíveis.")

        if value.departure_time <= timezone.now():
            raise serializers.ValidationError("Não é possível reservar passagens que já partiram.")

        return value

    def validate_payment_method(self, value):
        """Validate payment method is valid"""
        valid_methods = [choice[0] for choice in Ticket.PAYMENT_METHOD]
        if value not in valid_methods:
            raise serializers.ValidationError(f"Forma de pagamento inválida. Escolha entre: {valid_methods}")
        return value

    def validate(self, data):
        """Validate card subtype when payment method is cartao"""
        if data.get('payment_method') == 'cartao' and not data.get('subtype_card'):
            raise serializers.ValidationError({
                "subtype_card": "Subtipo de cartão é obrigatório quando a forma de pagamento é 'cartao'."
            })
        return data

    def create(self, validated_data):
        """Create ticket with atomic transaction and seat decrement"""
        passage = validated_data['passage']

        with transaction.atomic():
            passage_row = Passage.objects.select_for_update().get(pk=passage.pk)

            if passage_row.available_seats <= 0:
                raise serializers.ValidationError("Não há assentos disponíveis. Por favor, tente outra passagem.")

            passage_row.available_seats -= 1
            passage_row.save(update_fields=['available_seats'])

            validated_data['account'] = self.context['request'].user
            validated_data['price_paid'] = passage.price

            ticket = super().create(validated_data)

        return ticket


class TicketDetailSerializer(serializers.ModelSerializer):
    """Serializer completo com detalhes da passagem para consulta"""
    origin_name = serializers.CharField(source='passage.origin.name', read_only=True)
    destination_name = serializers.CharField(source='passage.destination.name', read_only=True)
    departure_time = serializers.DateTimeField(source='passage.departure_time', read_only=True)
    arrival_time = serializers.DateTimeField(source='passage.arrival_time', read_only=True)
    vessel_name = serializers.CharField(source='passage.vessel.name_vessel', read_only=True)
    passage_price = serializers.DecimalField(source='passage.price', max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Ticket
        fields = [
            'ticket_code', 'status', 'purchase_datetime', 'payment_method',
            'subtype_card', 'price_paid', 'origin_name', 'destination_name',
            'departure_time', 'arrival_time', 'vessel_name', 'passage_price'
        ]
        read_only_fields = fields


class TicketLookupSerializer(serializers.ModelSerializer):
    """Serializer para consulta de ticket pelo código único"""
    origin = serializers.SerializerMethodField()
    destination = serializers.SerializerMethodField()
    departure_time = serializers.SerializerMethodField()
    arrival_time = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = [
            'ticket_code', 'status', 'purchase_datetime', 'price_paid',
            'origin', 'destination', 'departure_time', 'arrival_time'
        ]
        read_only_fields = fields

    def get_origin(self, obj):
        return {
            'id': obj.passage.origin.id,
            'name': obj.passage.origin.name
        }

    def get_destination(self, obj):
        return {
            'id': obj.passage.destination.id,
            'name': obj.passage.destination.name
        }

    def get_departure_time(self, obj):
        return obj.passage.departure_time

    def get_arrival_time(self, obj):
        return obj.passage.arrival_time
