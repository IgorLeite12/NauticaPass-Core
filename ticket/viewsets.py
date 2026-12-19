import hashlib
import hmac
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import F
from rest_framework import mixins, viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from passage.models import Passage
from .models import Ticket, StatusTicket
from .serializers import TicketSerializer, TicketDetailSerializer, TicketLookupSerializer
from core.permissions import IsOwnerOrReadOnly


class TicketViewSet(mixins.CreateModelMixin,
                    mixins.ListModelMixin,
                    mixins.RetrieveModelMixin,
                    viewsets.GenericViewSet):
    """
    ViewSet para gerenciamento de tickets.

    - CREATE: Usuário autenticado cria ticket (reserva passagem)
    - LIST: Usuário vê apenas seus próprios tickets
    - RETRIEVE: Usuário vê detalhes do seu ticket
    - LOOKUP: Consulta pública pelo ticket_code (sem autenticação)
    - CANCEL: Dono do ticket cancela
    - PAYMENT_WEBHOOK: Gateway de pagamento confirma e emite o ticket

    Não há update nem delete: o status só muda por cancel e payment_webhook.
    """
    queryset = Ticket.objects.all()
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status', 'payment_method']

    def get_permissions(self):
        """Definir permissões baseadas na ação"""
        if self.action in ["lookup", "payment_webhook"]:
            # Consulta pública; o webhook é validado pela assinatura
            return []
        elif self.action == "create":
            # Criação requer autenticação
            return [IsAuthenticated()]
        elif self.action in ["list", "retrieve"]:
            # Operações padrão requerem autenticação e ownership
            return [IsAuthenticated(), IsOwnerOrReadOnly()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        """Retornar serializer apropriado baseado na ação"""
        if self.action == "lookup":
            return TicketLookupSerializer
        elif self.action == "retrieve":
            return TicketDetailSerializer
        return TicketSerializer

    def get_queryset(self):
        """Retornar apenas tickets do usuário autenticado"""
        user = self.request.user
        if user and user.is_authenticated:
            return Ticket.objects.filter(account=user)
        return Ticket.objects.none()

    def perform_create(self, serializer):
        """Associar ticket ao usuário autenticado"""
        serializer.save(account=self.request.user)

    @action(detail=False, methods=['get'], url_path='lookup/(?P<ticket_code>[A-Z0-9]{8})')
    def lookup(self, request, ticket_code=None):
        """
        Consulta pública de ticket pelo código único.

        GET /api/tickets/lookup/ABCD1234/

        Retorna informações básicas da viagem sem expor dados sensíveis.
        """
        try:
            ticket = Ticket.objects.select_related(
                'passage',
                'passage__origin',
                'passage__destination',
                'passage__vessel'
            ).get(ticket_code=ticket_code.upper())

            serializer = TicketLookupSerializer(ticket)
            return Response(serializer.data)
        except Ticket.DoesNotExist:
            return Response(
                {"detail": "Ticket não encontrado."},
                status=status.HTTP_404_NOT_FOUND
            )
        except Exception:
            return Response(
                {"detail": "Código de ticket inválido."},
                status=status.HTTP_400_BAD_REQUEST
            )

    @action(detail=False, methods=['get'])
    def my_tickets(self, request):
        """
        Lista todos os tickets do usuário autenticado.

        GET /api/tickets/my_tickets/
        """
        queryset = self.get_queryset().order_by('-purchase_datetime')
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = TicketDetailSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = TicketDetailSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], url_path='payment-webhook',
            authentication_classes=[])
    def payment_webhook(self, request):
        """
        Confirmação de pagamento: emite um ticket reservado.

        POST /api/ticket/payment-webhook/
        Corpo: {"ticket_code": "ABCD1234", "amount": "150.00"}
        Header X-Webhook-Signature: HMAC-SHA256 (hex) do corpo, com PAYMENT_WEBHOOK_SECRET.
        """
        if not self._has_valid_signature(request):
            return Response(
                {"detail": "Assinatura inválida."},
                status=status.HTTP_403_FORBIDDEN
            )

        try:
            payload = json.loads(request.body)
            ticket_code = str(payload['ticket_code'])
            amount = Decimal(str(payload['amount']))
        except (ValueError, KeyError, TypeError, InvalidOperation):
            return Response(
                {"detail": "Corpo inválido. Informe ticket_code e amount."},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            ticket = Ticket.objects.select_for_update().filter(ticket_code=ticket_code).first()

            if ticket is None:
                return Response(
                    {"detail": "Ticket não encontrado."},
                    status=status.HTTP_404_NOT_FOUND
                )

            if amount != ticket.price_paid:
                return Response(
                    {"detail": "Valor pago diferente do valor do ticket."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # O gateway pode reenviar a mesma confirmação
            if ticket.status != StatusTicket.EMITTED:
                if ticket.status != StatusTicket.RESERVED:
                    return Response(
                        {"detail": "Apenas tickets reservados podem ser emitidos."},
                        status=status.HTTP_409_CONFLICT
                    )
                ticket.status = StatusTicket.EMITTED
                ticket.save(update_fields=['status', 'updated_at'])

        return Response({"ticket_code": ticket.ticket_code, "status": ticket.status})

    def _has_valid_signature(self, request):
        secret = settings.PAYMENT_WEBHOOK_SECRET
        if not secret:
            return False
        expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
        received = request.headers.get('X-Webhook-Signature', '')
        return hmac.compare_digest(expected.encode(), received.encode())

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """
        Cancela um ticket.

        POST /api/tickets/{id}/cancel/
        """
        ticket = self.get_object()

        with transaction.atomic():
            # Trava a linha para não concorrer com o webhook ou outro cancelamento
            ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)

            if ticket.status == StatusTicket.CANCELED:
                return Response(
                    {"detail": "Ticket já está cancelado."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if ticket.status == StatusTicket.REIMBURSED:
                return Response(
                    {"detail": "Ticket reembolsado não pode ser cancelado."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if ticket.passage.departure_time <= timezone.now():
                return Response(
                    {"detail": "Não é possível cancelar tickets de passagens que já partiram."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            ticket.status = StatusTicket.CANCELED
            ticket.save(update_fields=['status', 'updated_at'])

            # Incrementar assentos disponíveis na passagem
            Passage.objects.filter(pk=ticket.passage_id).update(
                available_seats=F('available_seats') + 1
            )

        serializer = self.get_serializer(ticket)
        return Response(serializer.data)
