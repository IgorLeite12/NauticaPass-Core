from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from account.models import Account
from passage.models import City, Passage
from ticket.models import StatusTicket, Ticket
from vessel.models import Vessel


class PassageBaseTestCase(APITestCase):
    def setUp(self):
        self.owner = self.create_user("owner", "11111111111")
        self.other_owner = self.create_user("other", "22222222222")
        self.passenger = self.create_user("passenger", "33333333333")

        self.origin = City.objects.create(name="Rio de Janeiro")
        self.destination = City.objects.create(name="Salvador")
        self.vessel = self.create_vessel(self.owner)
        self.other_vessel = self.create_vessel(self.other_owner)

        self.available = self.create_passage(self.vessel)
        self.other_available = self.create_passage(self.other_vessel)
        self.departed = self.create_passage(self.vessel, days=-1)
        full_vessel = self.create_vessel(self.owner, capacity=1)
        self.sold_out = self.create_passage(full_vessel)
        Ticket.objects.create(account=self.passenger, passage=self.sold_out, payment_method="pix")
        self.inactive = self.create_passage(self.vessel, is_active=False)

    def create_user(self, username, cpf):
        return Account.objects.create_user(
            username=username, email=f"{username}@test.com", password="testpass123", cpf=cpf
        )

    def create_vessel(self, owner, capacity=100):
        return Vessel.objects.create(
            name_vessel="Navio Teste", owner=owner, capacity=capacity, navigation_type="balsa"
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
            **kwargs,
        )

    def payload(self, vessel):
        departure = timezone.now() + timedelta(days=10)
        return {
            "vessel": vessel.id,
            "origin": self.origin.id,
            "destination": self.destination.id,
            "departure_time": departure.isoformat(),
            "arrival_time": (departure + timedelta(hours=5)).isoformat(),
            "price": "100.00",
        }

    def detail_url(self, passage):
        return reverse("passage-detail", kwargs={"pk": passage.id})

    def listed_ids(self):
        response = self.client.get(reverse("passage-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return {item["id"] for item in response.data["results"]}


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

        self.assertEqual(
            self.listed_ids(),
            {
                self.available.id,
                self.other_available.id,
                self.departed.id,
                self.sold_out.id,
                self.inactive.id,
            },
        )


class PassageWriteTests(PassageBaseTestCase):
    def assert_cannot_write(self, expected_status):
        url = self.detail_url(self.available)
        responses = [
            self.client.post(reverse("passage-list"), self.payload(self.vessel)),
            self.client.put(url, self.payload(self.vessel)),
            self.client.patch(url, {"price": "1.00"}),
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

        response = self.client.post(reverse("passage-list"), self.payload(self.vessel))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        url = reverse("passage-detail", kwargs={"pk": response.data["id"]})

        response = self.client.patch(url, {"price": "120.00"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_owner_cannot_move_passage_to_others_vessel(self):
        self.client.force_authenticate(user=self.owner)
        response = self.client.patch(
            self.detail_url(self.available), {"vessel": self.other_vessel.id}
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class SeatAvailabilityTests(PassageBaseTestCase):
    def setUp(self):
        super().setUp()
        for _ in range(2):
            self.sell(self.available)
        self.client.force_authenticate(user=self.owner)

    def sell(self, passage, ticket_status=StatusTicket.RESERVED):
        return Ticket.objects.create(
            account=self.passenger,
            passage=passage,
            payment_method="pix",
            status=ticket_status,
        )

    def vessel_url(self):
        return reverse("vessel-detail", kwargs={"pk": self.vessel.id})

    def seats(self):
        return self.client.get(self.detail_url(self.available)).data["available_seats"]

    def test_owner_cannot_set_available_seats(self):
        response = self.client.patch(self.detail_url(self.available), {"available_seats": 9999})
        self.assertEqual(response.data["available_seats"], 98)

    def test_canceled_and_reimbursed_tickets_free_the_seat(self):
        self.sell(self.available, StatusTicket.CANCELED)
        self.sell(self.available, StatusTicket.REIMBURSED)
        self.assertEqual(self.seats(), 98)

    def test_capacity_change_is_reflected(self):
        response = self.client.patch(self.vessel_url(), {"capacity": 10})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.seats(), 8)

    def test_capacity_cannot_drop_below_sold(self):
        response = self.client.patch(self.vessel_url(), {"capacity": 1})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_move_to_vessel_smaller_than_sold(self):
        small = self.create_vessel(self.owner, capacity=1)
        response = self.client.patch(self.detail_url(self.available), {"vessel": small.id})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_moving_vessel_recalculates_seats(self):
        other = self.create_vessel(self.owner, capacity=5)
        response = self.client.patch(self.detail_url(self.available), {"vessel": other.id})
        self.assertEqual(response.data["available_seats"], 3)


class PassageValidationTests(PassageBaseTestCase):
    """Regras do model aplicadas na API, com login JWT como um cliente real."""

    def setUp(self):
        super().setUp()
        response = self.client.post(
            reverse("token_obtain_pair"),
            {"username": "owner", "password": "testpass123"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")

    def create(self, **changes):
        data = {**self.payload(self.vessel), **changes}
        data = {key: value for key, value in data.items() if value is not ...}
        return self.client.post(reverse("passage-list"), data, format="json")

    def patch(self, data):
        return self.client.patch(self.detail_url(self.available), data, format="json")

    def assert_rejected(self, response, field):
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn(field, response.data)

    def test_create_rejects_invalid_payloads(self):
        departure = timezone.now() + timedelta(days=10)
        before = (departure - timedelta(hours=1)).isoformat()
        cases = [
            ("arrival_time", {"departure_time": departure.isoformat(), "arrival_time": before}),
            (
                "arrival_time",
                {"departure_time": departure.isoformat(), "arrival_time": departure.isoformat()},
            ),
            ("destination", {"destination": self.origin.id}),
            # Omitir o horário gravaria "agora", antes da partida
            ("arrival_time", {"arrival_time": ...}),
            ("departure_time", {"departure_time": ...}),
            ("arrival_time", {"arrival_time": None}),
            ("departure_time", {"departure_time": None}),
        ]
        total = Passage.objects.count()

        for field, changes in cases:
            with self.subTest(changes=changes):
                self.assert_rejected(self.create(**changes), field)

        self.assertEqual(Passage.objects.count(), total)

    def test_partial_update_is_checked_against_saved_values(self):
        cases = [
            ("arrival_time", {"arrival_time": self.available.departure_time.isoformat()}),
            ("arrival_time", {"departure_time": self.available.arrival_time.isoformat()}),
            ("destination", {"destination": self.origin.id}),
            ("destination", {"origin": self.destination.id}),
            ("arrival_time", {"arrival_time": None}),
        ]
        fields = ("origin_id", "destination_id", "departure_time", "arrival_time")
        saved = Passage.objects.values(*fields).get(pk=self.available.pk)

        for field, data in cases:
            with self.subTest(data=data):
                self.assert_rejected(self.patch(data), field)

        self.assertEqual(Passage.objects.values(*fields).get(pk=self.available.pk), saved)

    def test_full_update_rejects_invalid_payload(self):
        data = {**self.payload(self.vessel), "destination": self.origin.id}
        response = self.client.put(self.detail_url(self.available), data, format="json")
        self.assert_rejected(response, "destination")

    def test_valid_changes_are_accepted(self):
        self.assertEqual(self.create().status_code, status.HTTP_201_CREATED)

        arrival = self.available.arrival_time + timedelta(hours=1)
        response = self.patch({"arrival_time": arrival.isoformat()})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
