from django.db import transaction
from rest_framework import serializers

from passage.models import Passage, City
from vessel.models import Vessel


class PassageSerializer(serializers.ModelSerializer):
    available_seats = serializers.IntegerField(read_only=True)

    class Meta:
        model = Passage
        fields = ['id',
                  'origin',
                  'destination',
                  'departure_time',
                  'arrival_time',
                  'price',
                  'available_seats',
                  'vessel']

    def validate_vessel(self, value):
        """Ensure the user owns the vessel when creating a passage"""
        request = self.context.get('request')
        if request and hasattr(request, 'user'):
            if value.owner != request.user:
                raise serializers.ValidationError("You must own the vessel to create a passage.")
        return value

    def update(self, instance, validated_data):
        vessel = validated_data.get('vessel')
        with transaction.atomic():
            if vessel and vessel.pk != instance.vessel_id:
                # Mesma ordem de trava da edição de embarcação: navio, depois passagem
                vessel = Vessel.objects.select_for_update().get(pk=vessel.pk)
                Passage.objects.select_for_update().get(pk=instance.pk)
                if instance.tickets.occupying_seat().count() > vessel.capacity:
                    raise serializers.ValidationError({
                        'vessel': 'A embarcação não comporta os tickets já vendidos.'
                    })
                validated_data['vessel'] = vessel
            passage = super().update(instance, validated_data)

        # Descarta a contagem anotada antes da alteração
        passage.__dict__.pop('occupied_seats', None)
        return passage

class CitySerializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = ['id', 'name']