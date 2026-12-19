from django.db.models import Q
from django.utils import timezone
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from passage.models import Passage, City
from .permissions import IsProprietarioOrReadOnly
from .serializers import PassageSerializer, CitySerializer
from rest_framework import viewsets
from django_filters.rest_framework import DjangoFilterBackend
from core.permissions import IsOwnerOrReadOnly


class PassageViewSet(viewsets.ModelViewSet):
    serializer_class = PassageSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['origin', 'destination', 'price']

    def get_permissions(self):
        # Leitura é pública; escrita exige autenticação e ser dono da embarcação
        if self.action in ["list", "retrieve"]:
            return [AllowAny()]
        return [IsOwnerOrReadOnly()]

    def get_queryset(self):
        queryset = Passage.objects.order_by('departure_time', 'id')

        # Na escrita, quem restringe ao dono é a permissão (403)
        if self.action not in ["list", "retrieve"]:
            return queryset

        available = Q(
            is_active=True,
            vessel__is_active=True,
            departure_time__gt=timezone.now(),
            available_seats__gt=0,
        )
        user = self.request.user
        if user.is_authenticated:
            # O dono também vê todas as próprias passagens
            return queryset.filter(available | Q(vessel__owner=user))
        return queryset.filter(available)


class CityListView(ListAPIView):
    queryset = City.objects.all()
    serializer_class = CitySerializer
    pagination_class = None
    permission_classes = [AllowAny]
