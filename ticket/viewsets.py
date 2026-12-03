from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from .models import Ticket, StatusTicket
from .serializers import TicketSerializer, TicketDetailSerializer, TicketLookupSerializer
from core.permissions import IsOwnerOrReadOnly


class TicketViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gerenciamento de tickets.

    - CREATE: Usuário autenticado cria ticket (reserva passagem)
    - LIST: Usuário vê apenas seus próprios tickets
    - RETRIEVE: Usuário vê detalhes do seu ticket
    - LOOKUP: Consulta pública pelo ticket_code (sem autenticação)
    """
    queryset = Ticket.objects.all()
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['status', 'payment_method']

    def get_permissions(self):
        """Definir permissões baseadas na ação"""
        if self.action == "lookup":
            # Consulta pública pelo código do ticket
            return []
        elif self.action == "create":
            # Criação requer autenticação
            return [IsAuthenticated()]
        elif self.action in ["list", "retrieve", "update", "partial_update", "destroy"]:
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

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """
        Cancela um ticket.

        POST /api/tickets/{id}/cancel/
        """
        ticket = self.get_object()

        if ticket.status == StatusTicket.CANCELED:
            return Response(
                {"detail": "Ticket já está cancelado."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if ticket.passage.departure_time <= timezone.now():
            return Response(
                {"detail": "Não é possível cancelar tickets de passagens que já partiram."},
                status=status.HTTP_400_BAD_REQUEST
            )

        ticket.status = StatusTicket.CANCELED
        ticket.save()

        # Incrementar assentos disponíveis na passagem
        ticket.passage.available_seats += 1
        ticket.passage.save(update_fields=['available_seats'])

        serializer = self.get_serializer(ticket)
        return Response(serializer.data)
