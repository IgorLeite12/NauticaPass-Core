import hashlib
import hmac
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from django.db import connection
from django.test import TestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from rest_framework import status
from rest_framework.test import APITestCase, APIClient, APITransactionTestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from account.models import Account
from passage.models import Passage, City
from vessel.models import Vessel
from .models import Ticket, StatusTicket
from .serializers import TicketSerializer


class TicketCreationTests(APITestCase):
    """Testes de criação de ticket"""

    def setUp(self):
        self.user = Account.objects.create_user(
            username='testuser',
            email='test@test.com',
            password='testpass123',
            cpf='11111111111'
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_can_create_ticket_for_future_passage(self):
        """Usuário pode criar ticket para passagem futura com assentos disponíveis"""
        city_origin = City.objects.create(name='Rio de Janeiro')
        city_dest = City.objects.create(name='Salvador')
        vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=100,
            navigation_type='maritima'
        )
        future_time = timezone.now() + timedelta(days=30)

        passage = Passage.objects.create(
            vessel=vessel,
            origin=city_origin,
            destination=city_dest,
            departure_time=future_time,
            arrival_time=future_time + timedelta(hours=10),
            price=150.00
        )

        response = self.client.post(reverse('ticket-list'), {
            'passage': passage.id,
            'payment_method': 'pix'
        })

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['account'], self.user.id)
        self.assertEqual(response.data['status'], StatusTicket.RESERVED)

        passage.refresh_from_db()
        self.assertEqual(passage.available_seats, 99)

    def test_cannot_create_ticket_for_passed_passage(self):
        """Usuário NÃO pode criar ticket para passagem que já partiu"""
        city_origin = City.objects.create(name='Rio de Janeiro')
        city_dest = City.objects.create(name='Salvador')
        vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=100,
            navigation_type='maritima'
        )
        past_time = timezone.now() - timedelta(days=1)

        passage = Passage.objects.create(
            vessel=vessel,
            origin=city_origin,
            destination=city_dest,
            departure_time=past_time,
            price=150.00
        )

        response = self.client.post(reverse('ticket-list'), {
            'passage': passage.id,
            'payment_method': 'pix'
        })

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_create_ticket_when_no_seats_available(self):
        """Usuário NÃO pode criar ticket quando passage está cheia"""
        city_origin = City.objects.create(name='Rio de Janeiro')
        city_dest = City.objects.create(name='Salvador')
        vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=1,
            navigation_type='maritima'
        )
        future_time = timezone.now() + timedelta(days=30)

        passage = Passage.objects.create(
            vessel=vessel,
            origin=city_origin,
            destination=city_dest,
            departure_time=future_time,
            price=150.00
        )
        Ticket.objects.create(account=self.user, passage=passage, payment_method='pix')

        response = self.client.post(reverse('ticket-list'), {
            'passage': passage.id,
            'payment_method': 'pix'
        })

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_ticket_code_is_auto_generated(self):
        """Código do ticket é gerado automaticamente"""
        city_origin = City.objects.create(name='Rio de Janeiro')
        city_dest = City.objects.create(name='Salvador')
        vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=100,
            navigation_type='maritima'
        )
        future_time = timezone.now() + timedelta(days=30)

        passage = Passage.objects.create(
            vessel=vessel,
            origin=city_origin,
            destination=city_dest,
            departure_time=future_time,
            price=150.00
        )

        response = self.client.post(reverse('ticket-list'), {
            'passage': passage.id,
            'payment_method': 'pix'
        })

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNotNone(response.data['ticket_code'])
        self.assertEqual(len(response.data['ticket_code']), 8)


class TicketPermissionTests(APITestCase):
    """Testes de permissão para Ticket"""

    def setUp(self):
        self.user1 = Account.objects.create_user(
            username='user1',
            email='user1@test.com',
            password='testpass123',
            cpf='11111111111'
        )
        self.user2 = Account.objects.create_user(
            username='user2',
            email='user2@test.com',
            password='testpass123',
            cpf='22222222222'
        )
        self.city_origin = City.objects.create(name='Rio de Janeiro')
        self.city_dest = City.objects.create(name='Salvador')
        self.vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user1,
            capacity=100,
            navigation_type='maritima'
        )
        self.future_time = timezone.now() + timedelta(days=30)
        self.passage = Passage.objects.create(
            vessel=self.vessel,
            origin=self.city_origin,
            destination=self.city_dest,
            departure_time=self.future_time,
            price=150.00
        )

    def test_unauthenticated_cannot_create_ticket(self):
        """Usuário não autenticado não pode criar ticket"""
        self.client = APIClient()
        response = self.client.post(reverse('ticket-list'), {
            'passage': self.passage.id,
            'payment_method': 'pix'
        })
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_user_sees_only_own_tickets(self):
        """Usuário só vê seus próprios tickets na listagem"""
        self.client = APIClient()
        self.client.force_authenticate(user=self.user1)

        Ticket.objects.create(account=self.user1, passage=self.passage, payment_method='pix')
        Ticket.objects.create(account=self.user2, passage=self.passage, payment_method='pix')

        response = self.client.get(reverse('ticket-list'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data['results']), 1)
        self.assertEqual(response.data['results'][0]['account'], self.user1.id)


class TicketLookupTests(APITestCase):
    """Testes de consulta pública pelo código do ticket"""

    def setUp(self):
        self.user = Account.objects.create_user(
            username='testuser',
            email='test@test.com',
            password='testpass123',
            cpf='11111111111'
        )
        self.city_origin = City.objects.create(name='Rio de Janeiro')
        self.city_dest = City.objects.create(name='Salvador')
        self.vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=100,
            navigation_type='maritima'
        )
        self.future_time = timezone.now() + timedelta(days=30)
        self.passage = Passage.objects.create(
            vessel=self.vessel,
            origin=self.city_origin,
            destination=self.city_dest,
            departure_time=self.future_time,
            price=150.00
        )
        self.ticket = Ticket.objects.create(
            account=self.user,
            passage=self.passage,
            payment_method='pix',
            ticket_code='TEST1234'
        )

    def test_public_can_lookup_ticket_by_code(self):
        """Qualquer pessoa pode consultar ticket pelo código"""
        self.client = APIClient()
        url = reverse('ticket-lookup', kwargs={'ticket_code': 'TEST1234'})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['ticket_code'], 'TEST1234')

    def test_lookup_returns_404_for_invalid_code(self):
        """Consulta retorna 404 para código inválido"""
        self.client = APIClient()
        # Código com 8 caracteres mas que não existe no banco
        url = reverse('ticket-lookup', kwargs={'ticket_code': 'ABCDEFGH'})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class TicketCancelTests(APITestCase):
    """Testes de cancelamento de ticket"""

    def setUp(self):
        self.user = Account.objects.create_user(
            username='testuser',
            email='test@test.com',
            password='testpass123',
            cpf='11111111111'
        )
        self.city_origin = City.objects.create(name='Rio de Janeiro')
        self.city_dest = City.objects.create(name='Salvador')
        self.vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=100,
            navigation_type='maritima'
        )
        self.future_time = timezone.now() + timedelta(days=30)
        self.passage = Passage.objects.create(
            vessel=self.vessel,
            origin=self.city_origin,
            destination=self.city_dest,
            departure_time=self.future_time,
            price=150.00
        )
        self.ticket = Ticket.objects.create(
            account=self.user,
            passage=self.passage,
            payment_method='pix',
            status=StatusTicket.RESERVED
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_user_can_cancel_own_ticket(self):
        """Usuário pode cancelar seu próprio ticket"""
        url = reverse('ticket-cancel', kwargs={'pk': self.ticket.id})
        response = self.client.post(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], StatusTicket.CANCELED)

        self.passage.refresh_from_db()
        self.assertEqual(self.passage.available_seats, 100)

    def test_user_cannot_cancel_already_canceled_ticket(self):
        """Usuário não pode cancelar ticket já cancelado"""
        self.ticket.status = StatusTicket.CANCELED
        self.ticket.save()

        url = reverse('ticket-cancel', kwargs={'pk': self.ticket.id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_cancel_others_ticket(self):
        """Usuário não pode cancelar ticket de outro usuário"""
        other_user = Account.objects.create_user(
            username='otheruser',
            email='other@test.com',
            password='testpass123',
            cpf='22222222222'
        )
        other_ticket = Ticket.objects.create(
            account=other_user,
            passage=self.passage,
            payment_method='pix'
        )

        url = reverse('ticket-cancel', kwargs={'pk': other_ticket.id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class TicketDetailTests(APITestCase):
    """Testes dos endpoints que usam o TicketDetailSerializer"""

    def setUp(self):
        self.user = Account.objects.create_user(
            username='detailuser',
            email='detail@test.com',
            password='testpass123',
            cpf='44444444444'
        )
        vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=100,
            navigation_type='balsa'
        )
        departure = timezone.now() + timedelta(days=30)
        passage = Passage.objects.create(
            vessel=vessel,
            origin=City.objects.create(name='Rio de Janeiro'),
            destination=City.objects.create(name='Salvador'),
            departure_time=departure,
            arrival_time=departure + timedelta(hours=10),
            price=150.00
        )
        self.ticket = Ticket.objects.create(
            account=self.user,
            passage=passage,
            payment_method='pix',
            price_paid=passage.price
        )
        self.client.force_authenticate(user=self.user)

    def assert_passage_data(self, data):
        self.assertEqual(data['origin_name'], 'Rio de Janeiro')
        self.assertEqual(data['destination_name'], 'Salvador')
        self.assertEqual(data['vessel_name'], 'Navio Teste')
        self.assertEqual(data['passage_price'], '150.00')
        self.assertIsNotNone(data['departure_time'])
        self.assertIsNotNone(data['arrival_time'])

    def test_retrieve_returns_passage_data(self):
        url = reverse('ticket-detail', kwargs={'pk': self.ticket.id})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assert_passage_data(response.data)

    def test_my_tickets_returns_passage_data(self):
        response = self.client.get(reverse('ticket-my-tickets'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        self.assert_passage_data(response.data['results'][0])


WEBHOOK_SECRET = 'segredo-de-teste'


@override_settings(PAYMENT_WEBHOOK_SECRET=WEBHOOK_SECRET)
class TicketStatusTests(APITestCase):
    """O status só muda por regras do servidor (pagamento e cancelamento)"""

    def setUp(self):
        self.user = Account.objects.create_user(
            username='statususer',
            email='status@test.com',
            password='testpass123',
            cpf='55555555555'
        )
        vessel = Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=self.user,
            capacity=100,
            navigation_type='balsa'
        )
        departure = timezone.now() + timedelta(days=30)
        self.passage = Passage.objects.create(
            vessel=vessel,
            origin=City.objects.create(name='Rio de Janeiro'),
            destination=City.objects.create(name='Salvador'),
            departure_time=departure,
            arrival_time=departure + timedelta(hours=10),
            price=150.00
        )
        self.ticket = Ticket.objects.create(
            account=self.user,
            passage=self.passage,
            payment_method='pix',
            price_paid=150
        )
        self.client.force_authenticate(user=self.user)
        self.detail_url = reverse('ticket-detail', kwargs={'pk': self.ticket.id})

    def forged_data(self):
        return {
            'passage': self.passage.id,
            'payment_method': 'pix',
            'status': StatusTicket.EMITTED,
            'price_paid': '1.00',
        }

    def assert_untouched(self):
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, StatusTicket.RESERVED)
        self.assertEqual(self.ticket.price_paid, 150)

    def send_webhook(self, amount='150.00', secret=WEBHOOK_SECRET, code=None, body=None):
        if body is None:
            body = json.dumps({
                'ticket_code': code or self.ticket.ticket_code,
                'amount': amount,
            })
        signature = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        self.client.force_authenticate(user=None)
        return self.client.post(
            '/api/ticket/payment-webhook/',
            data=body,
            content_type='application/json',
            HTTP_X_WEBHOOK_SIGNATURE=signature
        )

    def test_post_ignores_status_and_price(self):
        response = self.client.post(reverse('ticket-list'), self.forged_data())

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        ticket = Ticket.objects.get(pk=response.data['id'])
        self.assertEqual(ticket.status, StatusTicket.RESERVED)
        self.assertEqual(ticket.price_paid, 150)

    def test_put_is_not_allowed(self):
        response = self.client.put(self.detail_url, self.forged_data())

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assert_untouched()

    def test_patch_is_not_allowed(self):
        response = self.client.patch(self.detail_url, {'status': StatusTicket.EMITTED})

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assert_untouched()

    def test_delete_is_not_allowed(self):
        response = self.client.delete(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assert_untouched()

    def test_webhook_emits_reserved_ticket(self):
        response = self.send_webhook()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, StatusTicket.EMITTED)

    def test_webhook_can_be_repeated(self):
        self.send_webhook()
        response = self.send_webhook()

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_webhook_rejects_wrong_signature(self):
        response = self.send_webhook(secret='chave-errada')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assert_untouched()

    def test_webhook_rejects_unsigned_request_from_passenger(self):
        response = self.client.post(
            '/api/ticket/payment-webhook/',
            {'ticket_code': self.ticket.ticket_code, 'amount': '150.00'}
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assert_untouched()

    @override_settings(PAYMENT_WEBHOOK_SECRET='')
    def test_webhook_is_closed_without_configured_secret(self):
        response = self.send_webhook(secret='')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assert_untouched()

    def test_webhook_rejects_wrong_amount(self):
        response = self.send_webhook(amount='1.00')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assert_untouched()

    def test_webhook_rejects_invalid_body(self):
        for body in ('não é json', '[]', '{}', '{"ticket_code": "A", "amount": "abc"}'):
            response = self.send_webhook(body=body)

            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, body)
        self.assert_untouched()

    def test_webhook_unknown_ticket(self):
        response = self.send_webhook(code='ZZZZZZZZ')

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_webhook_does_not_emit_canceled_ticket(self):
        self.ticket.status = StatusTicket.CANCELED
        self.ticket.save()

        response = self.send_webhook()

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, StatusTicket.CANCELED)

    def test_cannot_cancel_reimbursed_ticket(self):
        self.ticket.status = StatusTicket.REIMBURSED
        self.ticket.save()

        response = self.client.post(reverse('ticket-cancel', kwargs={'pk': self.ticket.id}))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.passage.refresh_from_db()
        self.assertEqual(self.passage.available_seats, 100)


class TicketValidationTests(APITestCase):
    """Payloads inválidos na compra respondem 400 e não gravam ticket."""

    def setUp(self):
        self.user = Account.objects.create_user(
            username='passenger', email='passenger@test.com',
            password='testpass123', cpf='55555555555'
        )
        vessel = Vessel.objects.create(name_vessel='Navio', owner=self.user, capacity=10)
        departure = timezone.now() + timedelta(days=30)
        self.passage = Passage.objects.create(
            vessel=vessel,
            origin=City.objects.create(name='Belém'),
            destination=City.objects.create(name='Soure'),
            departure_time=departure,
            arrival_time=departure + timedelta(hours=3),
            price=50,
        )
        response = self.client.post(
            reverse('token_obtain_pair'),
            {'username': 'passenger', 'password': 'testpass123'},
            format='json',
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")

    def buy(self, **data):
        data.setdefault('passage', self.passage.id)
        return self.client.post(reverse('ticket-list'), data, format='json')

    def test_rejects_invalid_payment_data(self):
        cases = [
            ('subtype_card', {'payment_method': 'cartao'}),
            ('subtype_card', {'payment_method': 'cartao', 'subtype_card': ''}),
            ('subtype_card', {'payment_method': 'cartao', 'subtype_card': 'vale'}),
            ('subtype_card', {'payment_method': 'pix', 'subtype_card': 'credito'}),
            ('subtype_card', {'payment_method': 'dinheiro', 'subtype_card': 'debito'}),
            ('payment_method', {}),
            ('payment_method', {'payment_method': 'boleto'}),
        ]

        for field, data in cases:
            with self.subTest(data=data):
                response = self.buy(**data)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)

        self.assertFalse(Ticket.objects.exists())

    def test_accepts_valid_payment_data(self):
        for data in (
            {'payment_method': 'pix'},
            {'payment_method': 'dinheiro', 'subtype_card': ''},
            {'payment_method': 'cartao', 'subtype_card': 'credito'},
        ):
            with self.subTest(data=data):
                self.assertEqual(self.buy(**data).status_code, status.HTTP_201_CREATED)


@skipUnlessDBFeature('has_select_for_update')
class TicketConcurrencyTests(APITransactionTestCase):
    """Compras simultâneas em conexões reais; exige PostgreSQL."""

    def test_only_one_buyer_gets_the_last_seat(self):
        users = [
            Account.objects.create_user(
                username=f'buyer{n}', email=f'buyer{n}@test.com',
                password='testpass123', cpf=f'6666666666{n}'
            )
            for n in range(2)
        ]
        vessel = Vessel.objects.create(name_vessel='Navio', owner=users[0], capacity=1)
        departure = timezone.now() + timedelta(days=30)
        passage = Passage.objects.create(
            vessel=vessel,
            origin=City.objects.create(name='Belém'),
            destination=City.objects.create(name='Soure'),
            departure_time=departure,
            arrival_time=departure + timedelta(hours=3),
            price=50,
        )
        both_checked = threading.Barrier(2, timeout=10)
        validate = TicketSerializer.validate

        def validate_together(serializer, data):
            # Segura as duas compras depois da checagem de vaga sem trava
            both_checked.wait()
            return validate(serializer, data)

        def buy(user):
            try:
                client = APIClient()
                token = RefreshToken.for_user(user).access_token
                client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
                data = {'passage': passage.id, 'payment_method': 'pix'}
                return client.post(reverse('ticket-list'), data, format='json').status_code
            finally:
                connection.close()

        with patch.object(TicketSerializer, 'validate', validate_together):
            with ThreadPoolExecutor(max_workers=2) as pool:
                codes = sorted(pool.map(buy, users))

        self.assertEqual(codes, [status.HTTP_201_CREATED, status.HTTP_400_BAD_REQUEST])
        self.assertEqual(Ticket.objects.count(), 1)
