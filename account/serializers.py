from django.contrib.auth.hashers import make_password
from rest_framework import serializers
from user.models import User
from django.contrib.auth.models import Group



class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = Account
        fields = ['id',
                  'username',
                  'name',
                  'email',
                  'phone',
                  'nationality_type',
                  'cpf',
                  'birth_date',
                  'password']
        extra_kwargs = {
            'password': {'write_only': True, 'required': False},
            'cpf': {'required': False, 'allow_null': True, 'allow_blank': True},
        }

    def validate(self, attrs):
        if attrs.get('cpf') == '':
            attrs['cpf'] = None
        # phone é único: vazio precisa virar NULL para não colidir
        if attrs.get('phone') == '':
            attrs['phone'] = None
        return attrs

    def create(self, validated_data):
        account = Account(
            username=validated_data['username'],
            name=validated_data.get('name', ''),
            email=validated_data['email'],
            birth_date=validated_data.get('birth_date'),
            cpf=validated_data.get('cpf', None),
            phone=validated_data.get('phone'),
        )
        account.set_password(validated_data['password'])
        account.save()
        return account

    def update(self, instance, validated_data):
        if 'password' in validated_data:
            validated_data['password'] = make_password(validated_data['password'])
        return super().update(instance, validated_data)
    
    
    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")

        # Dados pessoais só para o próprio dono ou administradores
        user = getattr(request, "user", None)
        if not user or not (user.is_staff or user.id == instance.id):
            data.pop("cpf", None)
            data.pop("email", None)
            data.pop("phone", None)

        return data
