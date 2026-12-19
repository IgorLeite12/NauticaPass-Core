from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase, APIClient
from rest_framework_simplejwt.tokens import AccessToken
from account.models import Account
from core.permissions import IsOwnerOrReadOnly

User = get_user_model()


class AccountPermissionTests(APITestCase):
    """Testes de permissão para Account"""

    def setUp(self):
        # Criar usuários de teste
        self.owner = Account.objects.create_user(
            username='owner',
            email='owner@test.com',
            password='testpass123',
            name='Owner User',
            cpf='11111111111'
        )

        self.other_user = Account.objects.create_user(
            username='other',
            email='other@test.com',
            password='testpass123',
            name='Other User',
            cpf='22222222222'
        )

        self.url = reverse('account-detail', kwargs={'pk': self.owner.id})

    def test_owner_can_update_own_account(self):
        """Usuário dono pode atualizar sua própria conta"""
        self.client.force_authenticate(user=self.owner)

        response = self.client.patch(self.url, {
            'name': 'Updated Name',
            'email': 'newemail@test.com'
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.name, 'Updated Name')

    def test_other_user_cannot_update_owner_account(self):
        """Outro usuário NÃO pode atualizar conta de outro"""
        self.client.force_authenticate(user=self.other_user)

        response = self.client.patch(self.url, {
            'name': 'Hacked Name',
            'email': 'hacked@test.com'
        })

        # A conta de outro fica fora do queryset
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        # Verificar que os dados não foram alterados
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.name, 'Owner User')

    def test_unauthenticated_user_cannot_update(self):
        """Usuário não autenticado não pode atualizar conta"""
        response = self.client.patch(self.url, {
            'name': 'Hacked Name'
        })

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_user_can_view_own_account(self):
        """Usuário autenticado pode ver sua própria conta"""
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['id'], self.owner.id)

    def test_authenticated_user_cannot_view_other_account(self):
        """Usuário autenticado NÃO pode ver conta de outro"""
        self.client.force_authenticate(user=self.other_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unauthenticated_user_cannot_view(self):
        """Usuário não autenticado não pode visualizar conta"""
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class AccountCreationTests(APITestCase):
    """Testes de criação de conta"""

    def setUp(self):
        self.create_url = reverse('account-list')
        self.valid_data = {
            'username': 'newuser',
            'email': 'newuser@test.com',
            'password': 'SecurePass123!',
            'name': 'New User',
            'cpf': '33333333333',
            'phone': '11999999999',
            'birth_date': '1990-01-15'
        }

    def test_create_account_with_valid_data(self):
        """Criar conta com dados válidos"""
        response = self.client.post(self.create_url, self.valid_data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Account.objects.count(), 1)

        account = Account.objects.get(email=self.valid_data['email'])
        self.assertEqual(account.username, self.valid_data['username'])
        self.assertEqual(account.name, self.valid_data['name'])
        self.assertIsNotNone(account.pk)

    def test_create_account_saves_phone(self):
        """O telefone enviado no cadastro é salvo"""
        self.client.post(self.create_url, self.valid_data)

        account = Account.objects.get(username='newuser')
        self.assertEqual(account.phone, '11999999999')

    def test_create_accounts_with_blank_phone(self):
        """Telefone vazio é salvo como NULL e não conta como duplicado"""
        for username in ('first', 'second'):
            response = self.client.post(self.create_url, {
                'username': username,
                'email': f'{username}@test.com',
                'password': 'SecurePass123!',
                'phone': ''
            })

            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertIsNone(Account.objects.get(username=username).phone)

    def test_create_account_with_duplicate_email(self):
        """Tentar criar conta com email duplicado"""
        # Criar primeiro usuário
        Account.objects.create_user(
            username='existing1',
            email='duplicate@test.com',
            password='testpass123'
        )

        response = self.client.post(self.create_url, {
            'username': 'newuser',
            'email': 'duplicate@test.com',
            'password': 'SecurePass123!',
            'name': 'New User'
        })

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)
        self.assertIn('unique', str(response.data['email']).lower() or 'This email is already in use.')

    def test_create_account_with_duplicate_cpf(self):
        """Tentar criar conta com CPF duplicado"""
        # Criar primeiro usuário com CPF
        Account.objects.create_user(
            username='existing1',
            email='user1@test.com',
            password='testpass123',
            cpf='44444444444'
        )

        response = self.client.post(self.create_url, {
            'username': 'newuser',
            'email': 'new@test.com',
            'password': 'SecurePass123!',
            'name': 'New User',
            'cpf': '44444444444'
        })

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('cpf', response.data)

    def test_create_account_with_duplicate_phone(self):
        """Tentar criar conta com telefone duplicado"""
        # Criar primeiro usuário com telefone
        Account.objects.create_user(
            username='existing1',
            email='user1@test.com',
            password='testpass123',
            phone='22999999999'
        )

        response = self.client.post(self.create_url, {
            'username': 'newuser',
            'email': 'new@test.com',
            'password': 'SecurePass123!',
            'name': 'New User',
            'phone': '22999999999'
        })

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('phone', response.data)

    def test_create_account_without_required_fields(self):
        """Tentar criar conta sem campos obrigatórios"""
        # Sem username
        response = self.client.post(self.create_url, {
            'email': 'new@test.com',
            'password': 'SecurePass123!',
            'name': 'New User'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Sem email
        response = self.client.post(self.create_url, {
            'username': 'newuser',
            'password': 'SecurePass123!',
            'name': 'New User'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Sem password
        response = self.client.post(self.create_url, {
            'username': 'newuser',
            'email': 'new@test.com',
            'name': 'New User'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_account_password_not_in_response(self):
        """Senha não deve estar presente na resposta"""
        response = self.client.post(self.create_url, self.valid_data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn('password', response.data)


class AccountUpdateTests(APITestCase):
    """Testes de atualização de conta"""

    def setUp(self):
        self.user = Account.objects.create_user(
            username='testuser',
            email='test@test.com',
            password='testpass123',
            name='Test User',
            cpf='55555555555',
            phone='33333333333'
        )

        self.update_url = reverse('account-detail', kwargs={'pk': self.user.id})
        self.client = APIClient()

    def test_update_own_account_partial(self):
        """Atualizar própria conta com PATCH (parcial)"""
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(self.update_url, {
            'name': 'Updated Name'
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'Updated Name')

    def test_update_own_account_full(self):
        """Atualizar própria conta com PUT (completo)"""
        self.client.force_authenticate(user=self.user)

        data = {
            'username': 'updateduser',
            'email': 'updated@test.com',
            'name': 'Updated Name',
            'password': 'SecurePass123!'
        }

        response = self.client.put(self.update_url, data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, 'updateduser')
        self.assertEqual(self.user.email, 'updated@test.com')

    def test_update_account_change_email(self):
        """Atualizar conta mudando apenas email"""
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(self.update_url, {
            'email': 'newemail@test.com'
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'newemail@test.com')

    def test_update_own_account_cannot_change_cpf_to_duplicate(self):
        """Não pode atualizar CPF para valor duplicado"""
        # Criar outro usuário com CPF
        Account.objects.create_user(
            username='other',
            email='other@test.com',
            password='testpass123',
            cpf='66666666666'
        )

        self.client.force_authenticate(user=self.user)

        response = self.client.patch(self.update_url, {
            'cpf': '66666666666'
        })

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_account_password(self):
        """Atualizar senha da conta"""
        self.client.force_authenticate(user=self.user)

        new_password = 'NewSecurePass456!'
        response = self.client.patch(self.update_url, {
            'password': new_password
        })

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Verificar se a senha foi atualizada
        self.user.refresh_from_db()
        # A senha deve ser verificada com check_password
        self.assertTrue(self.user.check_password(new_password))

    def test_update_account_cannot_change_to_duplicate_phone(self):
        """Não pode atualizar telefone para valor duplicado"""
        # Criar outro usuário com telefone
        Account.objects.create_user(
            username='other',
            email='other@test.com',
            password='testpass123',
            phone='55555555555'
        )

        self.client.force_authenticate(user=self.user)

        response = self.client.patch(self.update_url, {
            'phone': '55555555555'
        })

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class AccountListAndDetailTests(APITestCase):
    """Testes de listagem e detalhamento"""

    def setUp(self):
        # Criar usuários de teste
        self.user1 = Account.objects.create_user(
            username='user1',
            email='user1@test.com',
            password='testpass123',
            name='User One',
            cpf='77777777777'
        )

        self.user2 = Account.objects.create_user(
            username='user2',
            email='user2@test.com',
            password='testpass123',
            name='User Two',
            cpf='88888888888'
        )

        self.list_url = reverse('account-list')
        self.detail_url = reverse('account-detail', kwargs={'pk': self.user1.id})
        self.client = APIClient()

    def test_list_accounts_requires_authentication(self):
        """Listar contas requer autenticação"""
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_returns_only_own_account(self):
        """Usuário comum lista apenas a própria conta"""
        self.client.force_authenticate(user=self.user1)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([u['id'] for u in response.data['results']], [self.user1.id])

    def test_filters_do_not_reveal_other_accounts(self):
        """Filtros não permitem consultar dados de outras contas"""
        self.client.force_authenticate(user=self.user1)

        for params in ({'cpf': '888'}, {'email': 'user2'}, {'name': 'Two'}):
            response = self.client.get(self.list_url, params)

            self.assertEqual(response.data['count'], 0, params)

    def test_admin_lists_all_accounts(self):
        """Administrador lista todas as contas"""
        self.user1.is_staff = True
        self.user1.save()
        self.client.force_authenticate(user=self.user1)

        response = self.client.get(self.list_url)

        self.assertEqual(
            [u['id'] for u in response.data['results']],
            [self.user1.id, self.user2.id]
        )

    def test_admin_views_but_cannot_change_other_account(self):
        """Administrador consulta outra conta, mas não altera nem exclui"""
        self.user1.is_staff = True
        self.user1.save()
        self.client.force_authenticate(user=self.user1)
        url = reverse('account-detail', kwargs={'pk': self.user2.id})

        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['cpf'], '88888888888')
        self.assertEqual(response.data['email'], 'user2@test.com')
        self.assertIn('phone', response.data)
        self.assertEqual(
            self.client.patch(url, {'name': 'Hacked'}).status_code,
            status.HTTP_403_FORBIDDEN
        )
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_detail_account_requires_authentication(self):
        """Visualizar conta detalhada requer autenticação"""
        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_detail_account_authenticated(self):
        """Usuário autenticado pode visualizar conta detalhada"""
        self.client.force_authenticate(user=self.user1)

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['id'], self.user1.id)
        self.assertEqual(response.data['username'], 'user1')

    def test_detail_own_account(self):
        """Visualizar própria conta"""
        self.client.force_authenticate(user=self.user1)

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['id'], self.user1.id)

    def test_detail_other_account(self):
        """Conta de outro usuário não é encontrada"""
        self.client.force_authenticate(user=self.user1)

        other_detail_url = reverse('account-detail', kwargs={'pk': self.user2.id})
        response = self.client.get(other_detail_url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class AccountDeleteTests(APITestCase):
    """Testes de deleção de conta"""

    def setUp(self):
        self.owner = Account.objects.create_user(
            username='owner',
            email='owner@test.com',
            password='testpass123',
            name='Owner User'
        )

        self.other_user = Account.objects.create_user(
            username='other',
            email='other@test.com',
            password='testpass123',
            name='Other User'
        )

        self.delete_url = reverse('account-detail', kwargs={'pk': self.owner.id})
        self.client = APIClient()

    def test_owner_can_delete_own_account(self):
        """Dono pode deletar sua própria conta"""
        self.client.force_authenticate(user=self.owner)

        response = self.client.delete(self.delete_url)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Account.objects.filter(id=self.owner.id).exists())

    def test_other_user_cannot_delete_owner_account(self):
        """Outro usuário NÃO pode deletar conta de outro"""
        self.client.force_authenticate(user=self.other_user)

        response = self.client.delete(self.delete_url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(Account.objects.filter(id=self.owner.id).exists())

    def test_unauthenticated_user_cannot_delete(self):
        """Usuário não autenticado não pode deletar conta"""
        response = self.client.delete(self.delete_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(Account.objects.filter(id=self.owner.id).exists())
