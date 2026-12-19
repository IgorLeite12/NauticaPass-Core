from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from account.models import Account
from passage.models import Passage, City
from vessel.models import Vessel


class PassageBaseTestCase(APITestCase):

    def setUp(self):
        self.owner = self.create_user('owner', '11111111111')
        self.other_owner = self.create_user('other', '22222222222')
        self.passenger = self.create_user('passenger', '33333333333')

        self.origin = City.objects.create(name='Rio de Janeiro')
        self.destination = City.objects.create(name='Salvador')
        self.vessel = self.create_vessel(self.owner)
        self.other_vessel = self.create_vessel(self.other_owner)

        self.available = self.create_passage(self.vessel)
        self.other_available = self.create_passage(self.other_vessel)
        self.departed = self.create_passage(self.vessel, days=-1)
        self.sold_out = self.create_passage(self.vessel, available_seats=0)
        self.inactive = self.create_passage(self.vessel, is_active=False)

    def create_user(self, username, cpf):
        return Account.objects.create_user(
            username=username,
            email=f'{username}@test.com',
            password='testpass123',
            cpf=cpf
        )

    def create_vessel(self, owner):
        return Vessel.objects.create(
            name_vessel='Navio Teste',
            owner=owner,
            capacity=100,
            navigation_type='balsa'
        )

    def create_passage(self, vessel, days=30, **kwargs):
        departure = timezone.now() + timedelta(days=days)
        return Passage.objects.create(
            vessel=vessel,
            origin=self.origin,
            destination=self.destination,
            departure_time=departure,
            arrival_time=departure + timedelta(hours=10),
            price=150.00,
            **kwargs
        )

    def payload(self, vessel):
        departure = timezone.now() + timedelta(days=10)
        return {
            'vessel': vessel.id,
            'origin': self.origin.id,
            'destination': self.destination.id,
            'departure_time': departure.isoformat(),
            'arrival_time': (departure + timedelta(hours=5)).isoformat(),
            'price': '100.00',
        }

    def detail_url(self, passage):
        return reverse('passage-detail', kwargs={'pk': passage.id})

    def listed_ids(self):
        response = self.client.get(reverse('passage-list'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return {item['id'] for item in response.data['results']}


class PassageReadTests(PassageBaseTestCase):

    def assert_sees_only_available(self):
        self.assertEqual(self.listed_ids(), {self.available.id, self.other_available.id})

        response = self.client.get(self.detail_url(self.available))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        for hidden in (self.departed, self.sold_out, self.inactive):
            response = self.client.get(self.detail_url(hidden))
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_anonymous_sees_available_passages(self):
        self.assert_sees_only_available()

    def test_passenger_sees_available_passages(self):
        self.client.force_authenticate(user=self.passenger)
        self.assert_sees_only_available()

    def test_owner_also_sees_all_own_passages(self):
        self.client.force_authenticate(user=self.owner)

        self.assertEqual(self.listed_ids(), {
            self.available.id, self.other_available.id,
            self.departed.id, self.sold_out.id, self.inactive.id,
        })


class PassageWriteTests(PassageBaseTestCase):

    def assert_cannot_write(self, expected_status):
        url = self.detail_url(self.available)
        responses = [
            self.client.post(reverse('passage-list'), self.payload(self.vessel)),
            self.client.put(url, self.payload(self.vessel)),
            self.client.patch(url, {'price': '1.00'}),
            self.client.delete(url),
        ]
        for response in responses:
            self.assertIn(response.status_code, expected_status)

        self.available.refresh_from_db()
        self.assertEqual(self.available.price, 150)
        self.assertEqual(Passage.objects.count(), 5)

    def test_anonymous_cannot_write(self):
        self.assert_cannot_write([status.HTTP_401_UNAUTHORIZED])

    def test_passenger_cannot_write(self):
        self.client.force_authenticate(user=self.passenger)
        # POST com barco alheio é barrado pelo serializer (400)
        self.assert_cannot_write([status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

    def test_other_owner_cannot_write(self):
        self.client.force_authenticate(user=self.other_owner)
        self.assert_cannot_write([status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

    def test_owner_can_create_update_and_delete(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.post(reverse('passage-list'), self.payload(self.vessel))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        url = reverse('passage-detail', kwargs={'pk': response.data['id']})

        response = self.client.patch(url, {'price': '120.00'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_owner_cannot_move_passage_to_others_vessel(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.patch(
            self.detail_url(self.available), {'vessel': self.other_vessel.id}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
