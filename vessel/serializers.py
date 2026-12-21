from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
import vessel.message as messages
from rest_framework.response import Response
from rest_framework.decorators import api_view
from rest_framework import status
from vessel.models import Vessel


class VesselSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vessel
        fields = ['id',
                  'name_vessel',
                  'owner',
                  'capacity',
                  'navigation_type']
        read_only_fields = ['owner']

    def update(self, instance, validated_data):
        with transaction.atomic():
            Vessel.objects.select_for_update().get(pk=instance.pk)
            capacity = validated_data.get('capacity')

            if capacity is not None:
                # Trava as passagens futuras para não concorrer com vendas
                passages = instance.passages.select_for_update().filter(
                    departure_time__gt=timezone.now()
                )
                for passage in passages:
                    sold = passage.tickets.occupying_seat().count()
                    if sold > capacity:
                        raise serializers.ValidationError({
                            'capacity': f'Há uma viagem futura com {sold} vagas vendidas.'
                        })

            return super().update(instance, validated_data)


@api_view(['POST'])
def validate_capacity(request):
    capacity = request.data.get('capacity')

    if capacity is None or not isinstance(capacity, (int, float)):
        return Response(
            {"error": messages.MUST_BE_NUMBER},
            status=status.HTTP_400_BAD_REQUEST
        )

    if capacity <= 0:
        return Response(
            {'error': messages.CAPACITY_MUST_BE_POSITIVE},
            status=status.HTTP_400_BAD_REQUEST
        )

    return Response(
        {'detail': messages.CAPACITY_VALIDATION_SUCCESS},
        status=status.HTTP_200_OK
    )
